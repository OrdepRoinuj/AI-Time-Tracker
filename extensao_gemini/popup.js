const NOMES = { gemini: "Gemini", chatgpt: "ChatGPT" };
const ROTULO = { "5h": "5 horas", semanal: "Semanal", mensal: "Mensal", diario: "Diário" };

function fmtHora(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function el(tag, cls, txt) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (txt !== undefined) e.textContent = txt;
  return e;
}

function linhas(servico, d) {
  if (servico === "gemini") {
    return [["Uso atual (5h)", d.atual], ["Semanal", d.semanal]]
      .filter(([, s]) => s && s.usado !== null)
      .map(([n, s]) => [n, 100 - s.usado, s.reset]);
  }
  return (d.janelas || []).map((j) => [ROTULO[j.janela] || j.titulo, j.restante, j.reset]);
}

async function render() {
  let { status = {}, intervaloMin, gemini, chatgpt, janelaReserva } = await chrome.storage.local.get(["status", "intervaloMin", "gemini", "chatgpt", "janelaReserva"]);
  if (status.quando) status = { gemini: status }; // formato antigo
  document.getElementById("intervalo").value = String(intervaloMin || 15);
  document.getElementById("gemini").checked = gemini !== false;
  document.getElementById("chatgpt").checked = chatgpt !== false;
  document.getElementById("janelaReserva").checked = janelaReserva === true;
  const c = document.getElementById("conteudo");
  c.replaceChildren();
  for (const s of ["gemini", "chatgpt"]) {
    const st = status[s];
    c.appendChild(el("h2", "", NOMES[s] + (st && st.dados && st.dados.plano ? ` · ${st.dados.plano}` : "")));
    if (!st) { c.appendChild(el("div", "sub", "Ainda sem leitura.")); continue; }
    if (st.erro) c.appendChild(el("div", "erro", "⚠ " + st.erro));
    if (st.dados) {
      for (const [nome, rest, reset] of linhas(s, st.dados)) {
        const l = el("div", "linha");
        l.appendChild(el("span", "", nome));
        l.appendChild(el("b", "", `${Math.round(rest)}% restante`));
        c.appendChild(l);
        c.appendChild(el("div", "sub", "Reseta " + fmtHora(reset)));
      }
    }
    if (st.erroApp) c.appendChild(el("div", "erro", "⚠ " + st.erroApp));
    c.appendChild(el("div", "sub", "Última leitura: " + fmtHora(st.quando)));
  }
}

document.getElementById("ler").onclick = async () => {
  await chrome.runtime.sendMessage({ tipo: "ler_agora" });
  document.getElementById("conteudo").textContent = "Lendo em segundo plano…";
  setTimeout(render, 15000);
};

document.getElementById("intervalo").onchange = async (e) => {
  await chrome.storage.local.set({ intervaloMin: parseInt(e.target.value, 10) });
  await chrome.runtime.sendMessage({ tipo: "reagendar" });
};
for (const s of ["gemini", "chatgpt", "janelaReserva"]) {
  document.getElementById(s).onchange = (e) => chrome.storage.local.set({ [s]: e.target.checked });
}

chrome.storage.onChanged.addListener(render);
render();
