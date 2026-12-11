// Lê o texto da página gemini.google.com/usage e extrai os limites.
// Não chama nenhuma API do Google: só interpreta o que aparece na tela.
// Funciona com a página em português e em inglês.

(function (root) {
  const MESES = {
    jan: 0, fev: 1, feb: 1, mar: 2, abr: 3, apr: 3, mai: 4, may: 4, jun: 5,
    jul: 6, ago: 7, aug: 7, set: 8, sep: 8, out: 9, oct: 9, nov: 10, dez: 11, dec: 11,
  };

  // Converte "17:42", "10 de dez., 8:42", "Dec 10, 8:42 AM", "5:42 PM" em Date (horário local).
  function parseReset(linha, agora) {
    if (!linha) return null;
    const t = linha.match(/(\d{1,2})[:h](\d{2})\s*([AaPp]\.?\s?[Mm]\.?)?/);
    if (!t) return null;
    let h = parseInt(t[1], 10);
    const m = parseInt(t[2], 10);
    if (t[3]) {
      const pm = /p/i.test(t[3]);
      if (pm && h < 12) h += 12;
      if (!pm && h === 12) h = 0;
    }
    let dia = null, mes = null;
    const pt = linha.match(/(\d{1,2})\s+de\s+([a-zç]{3})/i);          // 10 de dez.
    const en1 = linha.match(/\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\b/); // Dec 10
    const en2 = linha.match(/\b(\d{1,2})\s+([A-Za-z]{3})[a-z]*\b/);    // 10 Dec
    if (pt && MESES[pt[2].toLowerCase()] !== undefined) {
      dia = +pt[1]; mes = MESES[pt[2].toLowerCase()];
    } else if (en1 && MESES[en1[1].toLowerCase()] !== undefined) {
      dia = +en1[2]; mes = MESES[en1[1].toLowerCase()];
    } else if (en2 && MESES[en2[2].toLowerCase()] !== undefined) {
      dia = +en2[1]; mes = MESES[en2[2].toLowerCase()];
    }
    const d = new Date(agora.getTime());
    d.setSeconds(0, 0);
    d.setHours(h, m);
    if (mes !== null) {
      d.setMonth(mes, dia);
      if (d.getTime() < agora.getTime() - 86400000) d.setFullYear(d.getFullYear() + 1); // virada de ano
    } else if (/amanh|tomorrow/i.test(linha)) {
      d.setDate(d.getDate() + 1);
    } else if (d.getTime() < agora.getTime() - 60000) {
      d.setDate(d.getDate() + 1); // só a hora e ela já passou => amanhã
    }
    return d;
  }

  const RE_PCT = /(usad[ao]|used|uso)[^\d%]{0,20}(\d{1,3}(?:[.,]\d+)?)\s*%|(\d{1,3}(?:[.,]\d+)?)\s*%\s*(usad[ao]|used)/i;
  const RE_RESET = /(redefin|reinici|renov|reset|refresh)/i;

  function lerSecao(linhas, agora) {
    let usado = null, reset = null, linhaReset = null;
    for (const l of linhas) {
      if (usado === null) {
        const p = l.match(RE_PCT);
        if (p) usado = parseFloat((p[2] || p[3]).replace(",", "."));
      }
      if (reset === null && RE_RESET.test(l) && /\d{1,2}[:h]\d{2}/.test(l)) {
        reset = parseReset(l, agora);
        linhaReset = l;
      }
    }
    if (usado === null) { // texto quebrado em pedaços ("Quantidade usada:" / "0%")
      const p = linhas.join(" ").match(RE_PCT);
      if (p) usado = parseFloat((p[2] || p[3]).replace(",", "."));
    }
    return { usado, reset: reset ? reset.toISOString() : null, linha_reset: linhaReset };
  }

  function parseUsoGemini(texto, agora) {
    agora = agora || new Date();
    const linhas = String(texto || "").split(/\n+/).map((s) => s.trim()).filter(Boolean);
    const iAtual = linhas.findIndex((l) => /^(uso atual|current usage|current session|sessão atual)/i.test(l));
    const iSem = linhas.findIndex((l) => /^(limite semanal|weekly limit|weekly usage|uso semanal)/i.test(l));
    const iFim = linhas.findIndex((l, i) => i > Math.max(iSem, 0) &&
      /(fazer upgrade|upgrade|configura[cç][oõ]es de uso|usage settings|uso extra|extra usage)/i.test(l));
    if (iAtual < 0 && iSem < 0) return null;
    const fim = iFim > 0 ? iFim : linhas.length;
    const atual = iAtual >= 0 ? lerSecao(linhas.slice(iAtual, iSem > iAtual ? iSem : fim), agora) : null;
    const semanal = iSem >= 0 ? lerSecao(linhas.slice(iSem, fim), agora) : null;
    if ((!atual || atual.usado === null) && (!semanal || semanal.usado === null)) return null;
    const plano = (linhas.slice(0, 8).find((l) => /^(PRO|ULTRA|PLUS|FREE|GRATUITO)$/i.test(l)) || null);
    return { plano, atual, semanal, lido_em: agora.toISOString() };
  }

  // ---------------- ChatGPT (chatgpt.com/settings/usage) ----------------
  // Ex.: "Monthly usage limit" / "Resets in 29d 23h" / "100% remaining"
  //      "5-hour usage limit" / "Resets in 3h 12m" / "40% remaining"

  // "Resets in 29d 23h", "Redefine em 3 h 12 min", "in 2 days", "em 45 minutos"
  function parseRelativo(linha, agora) {
    const m = linha.match(/\b(?:in|em|após|daqui a)\s+(.+)$/i);
    if (!m) return null;
    const resto = m[1];
    let seg = 0, achou = false;
    const re = /(\d+(?:[.,]\d+)?)\s*(d|dias?|days?|h|hrs?|horas?|hours?|m|min|mins|minutos?|minutes?|s|seg|segundos?|seconds?)\b/gi;
    let x;
    while ((x = re.exec(resto)) !== null) {
      const v = parseFloat(x[1].replace(",", "."));
      const u = x[2].toLowerCase();
      achou = true;
      if (u.startsWith("d")) seg += v * 86400;
      else if (u.startsWith("h")) seg += v * 3600;
      else if (u.startsWith("m")) seg += v * 60;
      else seg += v;
    }
    return achou ? new Date(agora.getTime() + seg * 1000) : null;
  }

  const RE_CABECALHO_GPT = /^(5[- ]?hour|five[- ]hour|weekly|monthly|daily|limite (de uso )?(de 5 horas|semanal|mensal|diário)|uso (de 5 horas|semanal|mensal))\b.*(limit|limite|usage|uso)?/i;

  function nomeJanelaGPT(l) {
    if (/5|five|cinco/i.test(l)) return "5h";
    if (/week|seman/i.test(l)) return "semanal";
    if (/month|mensal/i.test(l)) return "mensal";
    if (/dai|diári/i.test(l)) return "diario";
    return l;
  }

  function parseUsoChatGPT(texto, agora) {
    agora = agora || new Date();
    const linhas = String(texto || "").split(/\n+/).map((s) => s.trim()).filter(Boolean);
    const janelas = [];
    for (let i = 0; i < linhas.length; i++) {
      const l = linhas[i];
      if (!RE_CABECALHO_GPT.test(l) || /^use |restore|restaurar/i.test(l) || l.length > 60) continue;
      let restante = null, usado = null, reset = null;
      for (let k = i + 1; k < Math.min(i + 6, linhas.length); k++) {
        const s = linhas[k];
        if (k > i + 1 && RE_CABECALHO_GPT.test(s)) break;
        const r = s.match(/(\d{1,3}(?:[.,]\d+)?)\s*%\s*(remaining|left|restante|dispon)/i);
        const u = s.match(/(\d{1,3}(?:[.,]\d+)?)\s*%\s*(used|usad)/i);
        if (r && restante === null) restante = parseFloat(r[1].replace(",", "."));
        if (u && usado === null) usado = parseFloat(u[1].replace(",", "."));
        if (!reset && /(reset|redefin|renov|reinici)/i.test(s)) {
          reset = parseRelativo(s, agora) || parseReset(s, agora);
        }
      }
      if (restante === null && usado !== null) restante = 100 - usado;
      if (restante === null) continue;
      janelas.push({ janela: nomeJanelaGPT(l), titulo: l, restante, reset: reset ? reset.toISOString() : null });
    }
    if (!janelas.length) return null;
    const iPlano = linhas.findIndex((l) => /^(your plan|seu plano)$/i.test(l));
    const plano = iPlano >= 0 ? linhas[iPlano + 1] || null : null;
    return { plano, janelas, lido_em: agora.toISOString() };
  }

  root.parseUsoGemini = parseUsoGemini;
  root.parseUsoChatGPT = parseUsoChatGPT;
  root.parseReset = parseReset;
  if (typeof module !== "undefined") module.exports = { parseUsoGemini, parseUsoChatGPT, parseReset, parseRelativo };
})(typeof self !== "undefined" ? self : globalThis);
