// Roda nas páginas de uso do Gemini e do ChatGPT. Espera os números aparecerem e manda para o background.
(function () {
  const servico = location.hostname.includes("chatgpt") ? "chatgpt" : "gemini";
  const parser = servico === "chatgpt" ? self.parseUsoChatGPT : self.parseUsoGemini;
  let enviado = false;
  const inicio = Date.now();

  // Junta os textos linha a linha sem depender de layout (funciona com a janela minimizada).
  function textoDaPagina() {
    const raiz = document.querySelector("main") || document.body;
    if (!raiz) return "";
    const partes = [];
    const w = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        const p = n.parentElement;
        if (!p || /^(SCRIPT|STYLE|NOSCRIPT)$/.test(p.tagName)) return NodeFilter.FILTER_REJECT;
        return n.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      },
    });
    while (w.nextNode()) partes.push(w.currentNode.nodeValue.trim());
    return partes.join("\n");
  }

  function tentar() {
    if (enviado) return;
    const texto = textoDaPagina();
    const dados = parser(texto, new Date());
    if (dados) {
      enviado = true;
      chrome.runtime.sendMessage({ tipo: "uso", servico, dados });
      return;
    }
    if (Date.now() - inicio < 25000) {
      setTimeout(tentar, 1000);
    } else {
      const inicioTxt = texto.slice(0, 600);
      const logado = !/sign in|log in|fazer login|entrar/i.test(inicioTxt);
      chrome.runtime.sendMessage({
        tipo: "falha",
        servico,
        motivo: logado ? "A página de uso não mostrou os números" : "Faça login neste navegador",
      });
    }
  }
  tentar();
})();
