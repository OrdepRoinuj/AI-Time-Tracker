// Service worker da extensão.
// Lê as páginas de uso (Gemini e ChatGPT) SEM abrir janelas: carrega cada página num iframe dentro
// de um documento oculto da própria extensão (chrome.offscreen). O content script lê os números
// dentro do iframe e o background envia ao app local (127.0.0.1).
//
// Para o iframe funcionar, removemos os cabeçalhos que proíbem a página de ser exibida em frame
// (X-Frame-Options / CSP), mas SOMENTE para frames abertos por esta extensão (initiatorDomains).
// Abas normais do navegador não são afetadas.

const APP = "http://127.0.0.1:47823/";
const SERVICOS = {
  gemini: { url: "https://gemini.google.com/usage", dominio: "gemini.google.com" },
  chatgpt: { url: "https://chatgpt.com/settings/usage?tab=overview", dominio: "chatgpt.com" },
};
const PADRAO = { intervaloMin: 15, gemini: true, chatgpt: true, janelaReserva: false };
const ESPERA_MS = 30000;
const REGRA_IFRAME_ID = 1;
const ALARME_LIMPEZA = "limpar_oculto";

async function config() {
  const c = await chrome.storage.local.get(Object.keys(PADRAO));
  return { ...PADRAO, ...c };
}

async function agendar() {
  const c = await config();
  await chrome.alarms.clear("ler_uso");
  chrome.alarms.create("ler_uso", { periodInMinutes: Math.max(5, c.intervaloMin), delayInMinutes: 0.2 });
}

async function inicializar() {
  await fecharOculto();
  await agendar();
}

chrome.runtime.onInstalled.addListener(inicializar);
chrome.runtime.onStartup.addListener(inicializar);
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "ler_uso") lerTodos(false);
  else if (a.name === ALARME_LIMPEZA && !emAndamento) fecharOculto();
});

// ---------- o que o app precisa ----------
async function precisaDoApp() {
  try {
    const r = await fetch(APP + "precisa", { signal: AbortSignal.timeout(3000) });
    if (!r.ok) return {};          // app antigo sem /precisa: lê tudo
    return await r.json();          // ex.: {"gemini": true, "chatgpt": false}
  } catch {
    return null;                    // app fechado
  }
}

let emAndamento = false;

async function lerTodos(forcar) {
  if (emAndamento) return;
  emAndamento = true;
  try {
    const c = await config();
    const precisa = await precisaDoApp();
    if (precisa === null && !forcar) {
      for (const s of Object.keys(SERVICOS)) if (c[s]) await salvarStatus(s, { erroApp: "AI Time Tracker não está aberto no PC" }, true);
      return;
    }
    const lista = Object.keys(SERVICOS).filter((s) => c[s] && (forcar || !precisa || precisa[s] !== false));
    if (!lista.length) return;
    await prepararOculto();
    for (const s of lista) {
      const ok = await lerOculto(s);
      if (!ok && c.janelaReserva) await lerComJanela(s);
    }
  } finally {
    await fecharOculto();
    emAndamento = false;
  }
}

// ---------- leitura oculta (offscreen + iframe) ----------
async function prepararOculto() {
  await chrome.alarms.create(ALARME_LIMPEZA, { delayInMinutes: 2 });
  try {
    await chrome.declarativeNetRequest.updateSessionRules({
      removeRuleIds: [REGRA_IFRAME_ID],
      addRules: [{
        id: REGRA_IFRAME_ID,
        priority: 1,
        action: {
          type: "modifyHeaders",
          responseHeaders: [
            { header: "x-frame-options", operation: "remove" },
            { header: "content-security-policy", operation: "remove" },
          ],
        },
        condition: {
          initiatorDomains: [chrome.runtime.id],
          requestDomains: Object.values(SERVICOS).map((s) => s.dominio),
          resourceTypes: ["sub_frame"],
        },
      }],
    });
    if (!(await chrome.offscreen.hasDocument())) {
      await chrome.offscreen.createDocument({
        url: "offscreen.html",
        reasons: ["DOM_SCRAPING"],
        justification: "Ler as porcentagens da página de limites de uso sem abrir janelas",
      });
    }
  } catch (e) {
    await fecharOculto();
    throw e;
  }
}

async function fecharOculto() {
  try { if (await chrome.offscreen.hasDocument()) await chrome.offscreen.closeDocument(); } catch {}
  try { await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [REGRA_IFRAME_ID] }); } catch {}
  try { await chrome.alarms.clear(ALARME_LIMPEZA); } catch {}
}

const esperando = {}; // servico -> resolve(bool)

function aguardar(s) {
  return new Promise((resolve) => {
    const t = setTimeout(() => { delete esperando[s]; resolve(false); }, ESPERA_MS);
    esperando[s] = (ok) => { clearTimeout(t); delete esperando[s]; resolve(ok); };
  });
}

async function lerOculto(s) {
  const espera = aguardar(s);
  try {
    await chrome.runtime.sendMessage({ alvo: "offscreen", tipo: "carregar", url: SERVICOS[s].url });
  } catch {
    // o documento oculto pode demorar um instante para registrar o listener
    await new Promise((r) => setTimeout(r, 500));
    try { await chrome.runtime.sendMessage({ alvo: "offscreen", tipo: "carregar", url: SERVICOS[s].url }); } catch {}
  }
  const ok = await espera;
  if (!ok) {
    const { status = {} } = await chrome.storage.local.get("status");
    if (!status[s] || !status[s].erro) {
      await salvarStatus(s, { erro: "Não consegui ler em segundo plano. Abra a página de uso uma vez para atualizar." }, true);
    }
  }
  return ok;
}

// ---------- reserva: janela minimizada (opcional, desligada por padrão) ----------
async function lerComJanela(s) {
  let w;
  try {
    w = await chrome.windows.create({ url: SERVICOS[s].url, state: "minimized", focused: false });
    await aguardar(s);
  } catch (e) {
    await salvarStatus(s, { erro: "Não consegui abrir a página de uso: " + e.message }, true);
  } finally {
    if (w) { try { await chrome.windows.remove(w.id); } catch {} }
  }
}

// ---------- envio ao app ----------
async function enviarAoApp(s, payload) {
  try {
    const r = await fetch(APP + s, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(5000),
    });
    return r.ok ? null : "AI Time Tracker respondeu HTTP " + r.status;
  } catch {
    return "AI Time Tracker não está aberto no PC";
  }
}

async function salvarStatus(s, st, mesclar) {
  const { status = {} } = await chrome.storage.local.get("status");
  status[s] = mesclar ? { ...(status[s] || {}), ...st, quando: (status[s] || {}).quando } : { ...st, quando: new Date().toISOString() };
  await chrome.storage.local.set({ status });
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.alvo === "offscreen") return false; // mensagem para o documento oculto
  (async () => {
    const s = msg.servico || "gemini";
    if (msg.tipo === "uso") {
      const erroApp = await enviarAoApp(s, msg.dados);
      await salvarStatus(s, { dados: msg.dados, erroApp });
      if (esperando[s]) esperando[s](true);
    } else if (msg.tipo === "falha") {
      // falha só é repassada ao app quando veio de uma leitura automática
      if (esperando[s]) {
        await enviarAoApp(s, { erro: msg.motivo, lido_em: new Date().toISOString() });
        await salvarStatus(s, { erro: msg.motivo }, true);
        esperando[s](false);
      }
    } else if (msg.tipo === "ler_agora") {
      await lerTodos(true);
    } else if (msg.tipo === "reagendar") {
      await agendar();
    }
    sendResponse({ ok: true });
  })();
  return true;
});
