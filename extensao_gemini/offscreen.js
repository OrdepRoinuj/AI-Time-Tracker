// Recebe do background a página a carregar no iframe oculto.
chrome.runtime.onMessage.addListener((msg) => {
  if (msg && msg.alvo === "offscreen" && msg.tipo === "carregar") {
    document.getElementById("f").src = msg.url;
  }
});
