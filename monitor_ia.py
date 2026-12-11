"""
AI Time Tracker (by OrdepRoinuj) — painel e ícone na bandeja do Windows.
Acompanha os limites do Claude e do Antigravity e o tempo de uso de Claude/Gemini/Antigravity.

Execute com:  pythonw monitor_ia.py   (ou use o iniciar.bat)
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

import nucleo as N

LOG = N.app_dir() / "monitor.log"
_log_handler = logging.handlers.RotatingFileHandler(
    LOG, maxBytes=1_000_000, backupCount=3, encoding="utf-8",
)
logging.basicConfig(
    level=logging.INFO,
    handlers=[_log_handler],
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("monitor_ia")

# ---- tema -------------------------------------------------------------------
BG = "#1b1b1f"
CARD = "#26262c"
TXT = "#ececf1"
SUB = "#9a9aa6"
VERDE = "#4caf50"
AMARELO = "#e0b341"
VERMELHO = "#e05252"
CINZA = "#5a5a64"
FONTE = "Segoe UI"

# ---- identidade ----------------------------------------------------------------
APP_NOME = "AI Time Tracker"
APP_AUTOR = "by OrdepRoinuj"
APP_VERSAO = N.APP_VERSAO
APP_POWERED = "powered by Gemi & Gravi"
ROTULO_TEMPO = {"Antigravity": "Antigravity IDE"}
RECURSOS = Path(__file__).resolve().parent / "recursos"


def cor_para(pct: float | None) -> str:
    if pct is None:
        return CINZA
    if pct <= 20:
        return VERMELHO
    if pct <= 50:
        return AMARELO
    return VERDE


def validar_alertas(texto: str) -> list[int]:
    """Analisa lista de alertas separada por vírgula; exige inteiros entre 1 e 99."""
    valores = [int(x) for x in texto.replace(";", ",").split(",") if x.strip()]
    if any(x < 1 or x > 99 for x in valores):
        raise ValueError("fora_da_faixa")
    return sorted(set(valores), reverse=True)


# ---- ícone da bandeja ---------------------------------------------------------

def desenhar_icone(pct: float | None):
    from PIL import Image, ImageDraw
    s = 64
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, s - 2, s - 2), fill=(38, 38, 44, 255))
    cor = cor_para(pct)
    rgb = tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5))
    d.arc((6, 6, s - 6, s - 6), 0, 360, fill=(70, 70, 78, 255), width=8)
    if pct is not None and pct > 0:
        d.arc((6, 6, s - 6, s - 6), -90, -90 + 360 * pct / 100, fill=rgb + (255,), width=8)
    elif pct is not None:
        d.ellipse((24, 24, 40, 40), fill=rgb + (255,))
    return img


# ---- aplicação ----------------------------------------------------------------

class App:
    def __init__(self) -> None:
        self.cfg = N.carregar_config()
        self.ag = N.AntigravityCliente()
        self.alertas = N.Alertas()
        self.tempo = N.RastreadorTempo()
        self.gpt_via_codex = False
        self.extensao = N.ReceptorExtensao(ao_receber=lambda srv, d: self.fila.put((srv, d)),
                                           precisa=self._o_que_a_extensao_le)
        self.extensao.iniciar()
        self.servicos: list[N.Servico] = []
        self.fila: queue.Queue = queue.Queue()
        self.ocupado = threading.Lock()
        self.icone = None
        self._assinatura_atual: tuple[Any, ...] | None = None
        self._refs: dict[str, Any] = {}

        self.root = tk.Tk()
        self.root.title(APP_NOME)
        self.root.configure(bg=BG)
        self._imagens: dict[str, tk.PhotoImage] = {}
        try:  # ícone da janela e da barra de tarefas
            icones = [self._img(n) for n in ("logo_256.png", "icone_64.png", "icone_32.png")]
            icones = [i for i in icones if i]
            if icones:
                self.root.iconphoto(True, *icones)
        except tk.TclError:
            log.exception("Falha ao definir o ícone da janela")
        self.root.geometry("520x680")
        self.root.minsize(460, 400)
        self.root.protocol("WM_DELETE_WINDOW", self.esconder)
        self._estilo()
        self._montar()

        if self.cfg.get("rastrear_tempo", True):
            self.tempo.ativo.set()
        self.tempo.filtro = lambda app: self.ativo(N.chave_servico(app) or "")
        self.tempo.iniciar()
        self.servicos = self._aplicar_ativos([])

        self._iniciar_bandeja()
        self.root.after(200, self._processar_fila)
        self.root.after(500, self.atualizar)
        self.root.after(30_000, self._tique)

    # ---------------- layout ----------------
    def _estilo(self) -> None:
        st = ttk.Style(self.root)
        st.theme_use("clam")
        for nome, cor in (("Verde", VERDE), ("Amarelo", AMARELO), ("Vermelho", VERMELHO), ("Cinza", CINZA)):
            st.configure(f"{nome}.Horizontal.TProgressbar", troughcolor="#3a3a42", background=cor,
                         bordercolor="#3a3a42", lightcolor=cor, darkcolor=cor, thickness=10)
        st.configure("TButton", font=(FONTE, 9), padding=(10, 4))

    def _img(self, nome: str) -> tk.PhotoImage | None:
        if nome not in self._imagens:
            p = RECURSOS / nome
            if not p.exists():
                return None
            try:
                self._imagens[nome] = tk.PhotoImage(file=str(p))
            except tk.TclError:
                return None
        return self._imagens[nome]

    def _montar(self) -> None:
        topo = tk.Frame(self.root, bg=BG)
        topo.pack(fill="x", padx=14, pady=(12, 6))
        logo = self._img("logo_cabecalho.png")
        if logo:
            tk.Label(topo, image=logo, bg=BG, bd=0).pack(side="left", padx=(0, 10))
        titulos = tk.Frame(topo, bg=BG)
        titulos.pack(side="left", anchor="center")
        tk.Label(titulos, text=APP_NOME, bg=BG, fg=TXT, font=(FONTE, 17, "bold"), anchor="w").pack(fill="x")
        tk.Label(titulos, text=APP_AUTOR, bg=BG, fg=VERMELHO, font=(FONTE, 9, "italic"), anchor="w").pack(fill="x")
        tk.Label(titulos, text=APP_VERSAO, bg=BG, fg=SUB, font=(FONTE, 8), anchor="w").pack(fill="x")
        botoes = tk.Frame(topo, bg=BG)
        botoes.pack(side="right", anchor="center")
        ttk.Button(botoes, text="⚙ Configurações", command=self.abrir_config).pack(side="right")
        ttk.Button(botoes, text="⟳ Atualizar", command=self.atualizar).pack(side="right", padx=6)

        self.lbl_rec = tk.Label(self.root, text="", bg=BG, fg=TXT, font=(FONTE, 10), wraplength=480,
                                justify="left", anchor="w")
        self.lbl_rec.pack(fill="x", padx=14, pady=(2, 6))

        # área rolável
        wrap = tk.Frame(self.root, bg=BG)
        wrap.pack(fill="both", expand=True, padx=(14, 4))
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.corpo = tk.Frame(self.canvas, bg=BG)
        self.corpo.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.corpo, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.root.bind("<MouseWheel>", self._ao_rolar)

        rod = tk.Frame(self.root, bg=BG)
        rod.pack(fill="x", padx=14, pady=8)
        self.lbl_status = tk.Label(rod, text="Carregando…", bg=BG, fg=SUB, font=(FONTE, 8), anchor="w")
        self.lbl_status.pack(side="left")
        tk.Label(rod, text=APP_POWERED, bg=BG, fg=SUB, font=(FONTE, 8, "italic")).pack(side="right")
        ttk.Button(rod, text="Diagnóstico", command=self.diagnostico).pack(side="right", padx=(0, 10))

    def _ao_rolar(self, event: tk.Event) -> None:
        if self.canvas.yview() == (0.0, 1.0) or not event.delta:
            return
        if abs(event.delta) < 120:
            passo = -1 if event.delta > 0 else 1
        else:
            passo = int(-event.delta / 120)
        self.canvas.yview_scroll(passo, "units")

    def _o_que_a_extensao_le(self) -> dict[str, bool]:
        """Chamado pela extensão: só lê o que está ativo e não vem de outra fonte."""
        return {
            "gemini": self.ativo("gemini"),
            "chatgpt": self.ativo("chatgpt") and not self.gpt_via_codex,
        }

    # ---------------- ativar / desativar ----------------
    def ativo(self, chave: str) -> bool:
        return bool(self.cfg.get("ativos", {}).get(chave, True))

    def _aplicar_ativos(self, lista: list[N.Servico]) -> list[N.Servico]:
        """Lista na ordem fixa; serviços desligados viram um card vazio 'desativado'."""
        por_chave = {N.chave_servico(s.nome): s for s in lista}
        out = []
        for k, (nome, _) in N.SERVICOS_APP.items():
            if not self.ativo(k):
                out.append(N.Servico(nome, desativado=True))
            else:
                out.append(por_chave.get(k) or N.Servico(nome, info="Aguardando a próxima atualização…"))
        return out

    def alternar(self, chave: str, ligado: bool) -> None:
        self.cfg.setdefault("ativos", {})[chave] = ligado
        N.salvar_config(self.cfg)
        nome = N.SERVICOS_APP[chave][0]
        if not ligado:  # esquece o histórico de alertas para não avisar errado ao religar
            self.alertas.ultimo = {k: v for k, v in self.alertas.ultimo.items() if not k.startswith(nome + "|")}
        self.servicos = self._aplicar_ativos([s for s in self.servicos if not s.desativado])
        self.renderizar()
        if ligado:
            self.atualizar()

    def _apps_tempo_ativos(self) -> tuple[str, ...]:
        return tuple(app for k, (_, app) in N.SERVICOS_APP.items() if self.ativo(k))

    def _assinatura_layout(self) -> tuple[Any, ...]:
        servicos_sig = tuple(
            (
                N.chave_servico(s.nome),
                bool(s.desativado),
                bool(s.erro),
                tuple((g.nome, tuple(j.nome for j in g.janelas)) for g in s.grupos),
            )
            for s in self.servicos
        )
        return (servicos_sig, (bool(self.cfg.get("rastrear_tempo", True)), self._apps_tempo_ativos()))

    @staticmethod
    def _atualizar_lbl_info(hdr: tk.Widget, lbl: tk.Label, texto: str | None) -> None:
        if texto:
            lbl.configure(text=texto)
            if not lbl.winfo_manager():
                lbl.pack(fill="x", after=hdr)
        else:
            lbl.configure(text="")
            if lbl.winfo_manager():
                lbl.pack_forget()

    def _card(self, titulo: str, subtitulo: str | None = None,
              chave: str | None = None) -> tuple[tk.Frame, tk.Widget, tk.Label]:
        f = tk.Frame(self.corpo, bg=CARD, padx=14, pady=10)
        f.pack(fill="x", pady=6, padx=(0, 8))
        if chave:
            ligado = self.ativo(chave)
            var = tk.BooleanVar(value=ligado)
            cb = tk.Checkbutton(f, text=" " + titulo, variable=var, bg=CARD, fg=TXT if ligado else SUB,
                                selectcolor="#3a3a42", activebackground=CARD, activeforeground=TXT,
                                font=(FONTE, 11, "bold"), anchor="w", bd=0, highlightthickness=0,
                                cursor="hand2", command=lambda: self.alternar(chave, var.get()))
            cb.var = var  # mantém a referência viva
            cb.pack(fill="x")
            hdr: tk.Widget = cb
        else:
            hdr = tk.Label(f, text=titulo, bg=CARD, fg=TXT, font=(FONTE, 11, "bold"), anchor="w")
            hdr.pack(fill="x")
        lbl_info = tk.Label(f, text="", bg=CARD, fg=SUB, font=(FONTE, 8), anchor="w", justify="left",
                            wraplength=440)
        self._atualizar_lbl_info(hdr, lbl_info, subtitulo)
        return f, hdr, lbl_info

    @staticmethod
    def _atualizar_linha(ref: dict[str, Any], j: N.Janela, bloqueado_por_5h: bool = False) -> None:
        cor = cor_para(j.restante)
        nome_estilo = {VERDE: "Verde", AMARELO: "Amarelo", VERMELHO: "Vermelho"}.get(cor, "Cinza")
        pct = "—" if j.restante is None else f"{j.restante:.0f}% restante"
        ref["lbl_pct"].configure(text=pct, fg=cor)
        ref["pb"].configure(style=f"{nome_estilo}.Horizontal.TProgressbar", value=j.restante or 0)
        if j.reseta_em:
            verbo = "Volta" if (j.restante or 0) <= 0 else "Reseta"
            det = f"{verbo} em {N.formatar_duracao(j.reseta_em)} · {N.formatar_hora_local(j.reseta_em)}"
        else:
            det = ""
        if bloqueado_por_5h:
            det += ("\n" if det else "") + "Não se aplica enquanto o limite de 5 horas estiver zerado."
        lbl_det: tk.Label = ref["lbl_det"]
        if det:
            lbl_det.configure(text=det)
            if not lbl_det.winfo_manager():
                lbl_det.pack(fill="x")
        else:
            lbl_det.configure(text="")
            if lbl_det.winfo_manager():
                lbl_det.pack_forget()

    def _linha(self, pai: tk.Frame, j: N.Janela, bloqueado_por_5h: bool = False) -> dict[str, Any]:
        lin = tk.Frame(pai, bg=CARD)
        lin.pack(fill="x", pady=(6, 0))
        cab = tk.Frame(lin, bg=CARD)
        cab.pack(fill="x")
        tk.Label(cab, text=j.nome, bg=CARD, fg=TXT, font=(FONTE, 9), anchor="w").pack(side="left")
        lbl_pct = tk.Label(cab, text="", bg=CARD, fg=CINZA, font=(FONTE, 9, "bold"))
        lbl_pct.pack(side="right")
        pb = ttk.Progressbar(lin, style="Cinza.Horizontal.TProgressbar", maximum=100, value=0)
        pb.pack(fill="x", pady=(3, 1))
        lbl_det = tk.Label(lin, text="", bg=CARD, fg=SUB, font=(FONTE, 8), anchor="w", justify="left",
                           wraplength=440)
        ref = {"lbl_pct": lbl_pct, "pb": pb, "lbl_det": lbl_det}
        self._atualizar_linha(ref, j, bloqueado_por_5h=bloqueado_por_5h)
        return ref

    def _atualizar_recomendacoes(self) -> None:
        claude = next((s for s in self.servicos if s.nome.startswith("Claude")), None)
        ag = next((s for s in self.servicos if s.nome.startswith("Antigravity")), None)
        gem = next((s for s in self.servicos if s.nome.startswith("Gemini")), None)
        gpt = next((s for s in self.servicos if s.nome.startswith("ChatGPT")), None)
        rec = [r for r in (N.recomendacao(claude, ag), N.recomendacao_gemini(gem, ag),
                           N.recomendacao_chatgpt(gpt)) if r]
        self.lbl_rec.configure(text="\n".join(rec))

    def _atualizar_in_place(self) -> None:
        self._atualizar_recomendacoes()
        for s, sref in zip(self.servicos, self._refs.get("servicos", [])):
            if s.desativado:
                continue
            self._atualizar_lbl_info(sref["hdr"], sref["lbl_info"], s.info)
            if s.erro:
                if sref["lbl_erro"] is not None:
                    sref["lbl_erro"].configure(text="⚠ " + s.erro)
                continue
            for g, grefs in zip(s.grupos, sref["grupos"]):
                cinco_zerado = any("5" in j.nome and (j.restante or 0) <= 0 and j.restante is not None
                                   for j in g.janelas) and s.nome.startswith("Antigravity")
                for j, jref in zip(g.janelas, grefs):
                    self._atualizar_linha(jref, j, bloqueado_por_5h=cinco_zerado and "seman" in j.nome.lower())

        tempo_refs: dict[str, dict[str, tk.Label]] = self._refs.get("tempo", {})
        if tempo_refs:
            res = self.tempo.resumo()
            for app, tref in tempo_refs.items():
                hoje, sem = res.get(app, (0.0, 0.0))
                tref["lbl_hoje"].configure(text=f"hoje {N.formatar_tempo(hoje)}")
                tref["lbl_sem"].configure(text=f"7 dias: {N.formatar_tempo(sem)}")

    def renderizar(self) -> None:
        sig = self._assinatura_layout()
        if sig == self._assinatura_atual:
            self._atualizar_in_place()
            self._atualizar_bandeja()
            return

        topo = self.canvas.yview()[0]
        for w in self.corpo.winfo_children():
            w.destroy()

        self._atualizar_recomendacoes()
        servicos_refs: list[dict[str, Any]] = []

        for s in self.servicos:
            chave = N.chave_servico(s.nome)
            if s.desativado:
                _, hdr, lbl_info = self._card(
                    s.nome, "Monitoramento desativado. Marque a caixa para voltar a acompanhar.", chave,
                )
                servicos_refs.append({"hdr": hdr, "lbl_info": lbl_info, "lbl_erro": None, "grupos": []})
                continue
            card, hdr, lbl_info = self._card(s.nome, s.info, chave)
            if s.erro:
                lbl_erro = tk.Label(card, text="⚠ " + s.erro, bg=CARD, fg=AMARELO, font=(FONTE, 9), wraplength=440,
                                    justify="left", anchor="w")
                lbl_erro.pack(fill="x", pady=(6, 0))
                servicos_refs.append({"hdr": hdr, "lbl_info": lbl_info, "lbl_erro": lbl_erro, "grupos": []})
                continue
            grupos_refs: list[list[dict[str, Any]]] = []
            for g in s.grupos:
                if len(s.grupos) > 1 or g.nome not in ("Plano Claude", "Plano Gemini", "Plano ChatGPT"):
                    tk.Label(card, text=g.nome, bg=CARD, fg=TXT, font=(FONTE, 9, "bold"),
                             anchor="w").pack(fill="x", pady=(8, 0))
                cinco_zerado = any("5" in j.nome and (j.restante or 0) <= 0 and j.restante is not None
                                   for j in g.janelas) and s.nome.startswith("Antigravity")
                grefs = [
                    self._linha(card, j, bloqueado_por_5h=cinco_zerado and "seman" in j.nome.lower())
                    for j in g.janelas
                ]
                grupos_refs.append(grefs)
            servicos_refs.append({"hdr": hdr, "lbl_info": lbl_info, "lbl_erro": None, "grupos": grupos_refs})

        # tempo de uso
        tempo_refs: dict[str, dict[str, tk.Label]] = {}
        if self.cfg.get("rastrear_tempo", True):
            card, _, _ = self._card(
                "Tempo de uso (janela ativa)",
                "Conta só quando a janela está em primeiro plano e você não está ausente",
            )
            res = self.tempo.resumo()
            apps = self._apps_tempo_ativos()
            if not apps:
                tk.Label(card, text="Nenhuma IA ativa.", bg=CARD, fg=SUB, font=(FONTE, 9),
                         anchor="w").pack(fill="x", pady=(5, 0))
            for app in apps:
                hoje, sem = res.get(app, (0.0, 0.0))
                lin = tk.Frame(card, bg=CARD)
                lin.pack(fill="x", pady=(5, 0))
                tk.Label(lin, text=ROTULO_TEMPO.get(app, app), bg=CARD, fg=TXT, font=(FONTE, 9), width=15,
                         anchor="w").pack(side="left")
                lbl_hoje = tk.Label(lin, text=f"hoje {N.formatar_tempo(hoje)}", bg=CARD, fg=TXT,
                                    font=(FONTE, 9, "bold"))
                lbl_hoje.pack(side="left", padx=8)
                lbl_sem = tk.Label(lin, text=f"7 dias: {N.formatar_tempo(sem)}", bg=CARD, fg=SUB,
                                   font=(FONTE, 8))
                lbl_sem.pack(side="right")
                tempo_refs[app] = {"lbl_hoje": lbl_hoje, "lbl_sem": lbl_sem}

        self._refs = {"servicos": servicos_refs, "tempo": tempo_refs}
        self._assinatura_atual = sig
        self.root.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(topo)
        self._atualizar_bandeja()

    # ---------------- dados ----------------
    def atualizar(self) -> None:
        if not self.ocupado.acquire(blocking=False):
            return
        self.lbl_status.configure(text="Atualizando…")

        def trabalho() -> None:
            try:
                busca = {
                    "claude": lambda: N.buscar_claude(self.cfg),
                    "gemini": self.extensao.gemini,
                    "chatgpt": self.extensao.chatgpt,
                    "antigravity": self.ag.buscar,
                }
                res = [f() for k, f in busca.items() if self.ativo(k)]
                gpt = next((x for x in res if N.chave_servico(x.nome) == "chatgpt"), None)
                if gpt is not None:
                    self.gpt_via_codex = not gpt.erro and "login do Codex" in (gpt.info or "")
                for s in res:
                    s.atualizado = s.atualizado or N.agora()
                self.fila.put(("dados", res))
            finally:
                self.ocupado.release()

        threading.Thread(target=trabalho, daemon=True).start()

    def _processar_fila(self) -> None:
        try:
            while True:
                tipo, val = self.fila.get_nowait()
                if tipo == "dados":
                    val = [s for s in val if self.ativo(N.chave_servico(s.nome) or "")]  # desligado no meio do caminho
                    self.servicos = self._aplicar_ativos(val)
                    self.renderizar()
                    hora = N.agora().astimezone().strftime("%H:%M")
                    self.lbl_status.configure(text=f"Atualizado às {hora} · a cada {self.intervalo_min()} min")
                    for titulo, msg in self.alertas.verificar(val, self.cfg.get("alertas", [20, 5])):
                        self.notificar(titulo, msg)
                elif tipo == "chatgpt":
                    if self.ativo("chatgpt"):
                        self.atualizar()  # pode consultar o Codex: roda fora da interface
                elif tipo == "gemini":
                    if not self.ativo("gemini"):
                        continue
                    gem = self.extensao.gemini()
                    self.servicos = [gem if N.chave_servico(s.nome) == "gemini" else s for s in self.servicos]
                    self.renderizar()
                    for titulo, msg in self.alertas.verificar([gem], self.cfg.get("alertas", [20, 5])):
                        self.notificar(titulo, msg)
                elif tipo == "mostrar":
                    self.mostrar()
                elif tipo == "atualizar":
                    self.atualizar()
                elif tipo == "sair":
                    self.sair()
                    return
        except queue.Empty:
            pass
        self.root.after(200, self._processar_fila)

    def intervalo_min(self) -> int:
        try:
            return max(2, min(60, int(self.cfg.get("intervalo_min", 3))))
        except (TypeError, ValueError):
            return 3

    def _tique(self) -> None:
        """A cada 30 s: redesenha contagens; no intervalo configurado: busca dados."""
        self._seg = getattr(self, "_seg", 0) + 30
        if self._seg >= self.intervalo_min() * 60:
            self._seg = 0
            self.atualizar()
        elif self.servicos and self.root.state() != "withdrawn":
            self.renderizar()
        else:
            self._atualizar_bandeja()
        self.root.after(30_000, self._tique)

    # ---------------- bandeja ----------------
    def _iniciar_bandeja(self) -> None:
        try:
            import pystray
        except ImportError:
            log.warning("pystray não instalado; sem ícone na bandeja")
            return
        menu = pystray.Menu(
            pystray.MenuItem("Abrir painel", lambda *_: self.fila.put(("mostrar", None)), default=True),
            pystray.MenuItem("Atualizar agora", lambda *_: self.fila.put(("atualizar", None))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair", lambda *_: self.fila.put(("sair", None))),
        )
        self.icone = pystray.Icon("MonitorIA", desenhar_icone(None), APP_NOME, menu)
        self.icone.run_detached()

    def _resumo_tooltip(self) -> tuple[str, float | None]:
        partes, piores = [], []
        for s in self.servicos:
            if s.erro:
                continue
            for g in s.grupos:
                d = g.disponivel
                if d is None:
                    continue
                if s.nome.startswith("Claude") or "claude" in g.nome.lower():
                    piores.append(d)
                if s.nome.startswith("Claude"):
                    nome = "Claude"
                elif s.nome.startswith("Gemini"):
                    nome = "Gemini"
                elif s.nome.startswith("ChatGPT"):
                    nome = "GPT"
                else:
                    nome = "AG " + g.nome.split()[0]
                txt = f"{nome}: {d:.0f}%"
                if d <= 0 and g.libera_em:
                    txt += f" (volta {N.formatar_duracao(g.libera_em)})"
                partes.append(txt)
        tip = APP_NOME + "\n" + ("\n".join(partes) if partes else "sem dados")
        return tip[:127], (max(piores) if piores else None)

    def _atualizar_bandeja(self) -> None:
        if not self.icone:
            return
        tip, melhor = self._resumo_tooltip()
        try:
            self.icone.title = tip
            self.icone.icon = desenhar_icone(melhor)
        except Exception:  # noqa: BLE001
            log.exception("Falha ao atualizar ícone")

    def notificar(self, titulo: str, msg: str) -> None:
        if self.icone:
            try:
                self.icone.notify(msg, titulo)
            except Exception:  # noqa: BLE001
                log.exception("Falha na notificação")

    # ---------------- janela ----------------
    def mostrar(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if self.servicos:
            self.renderizar()

    def esconder(self) -> None:
        self.root.withdraw()
        if self.icone and not getattr(self, "_avisou", False):
            self._avisou = True
            self.notificar(f"{APP_NOME} continua rodando", "Clique no ícone da bandeja para abrir o painel.")

    def sair(self) -> None:
        self.tempo.parar()
        self.extensao.parar()
        if self.icone:
            self.icone.stop()
        self.root.destroy()

    def diagnostico(self) -> None:
        p = N.salvar_diagnostico(self.servicos)
        if N.IS_WINDOWS:
            os.startfile(p.parent)  # type: ignore[attr-defined]
        messagebox.showinfo("Diagnóstico", f"Respostas salvas (sem dados pessoais) em:\n{p}\n\nLog: {LOG}")

    # ---------------- configurações ----------------
    def abrir_config(self) -> None:
        w = tk.Toplevel(self.root)
        w.title("Configurações")
        w.configure(bg=BG, padx=16, pady=14)
        w.transient(self.root)
        w.grab_set()

        def rot(t: str, sub: str | None = None) -> None:
            tk.Label(w, text=t, bg=BG, fg=TXT, font=(FONTE, 10, "bold"), anchor="w").pack(fill="x", pady=(10, 0))
            if sub:
                tk.Label(w, text=sub, bg=BG, fg=SUB, font=(FONTE, 8), anchor="w", justify="left",
                         wraplength=460).pack(fill="x")

        rot("Cookie do claude.ai",
            "1) Abra claude.ai no navegador (logado)  2) F12 → Aplicativo/Application → Cookies → "
            "https://claude.ai  3) Copie o valor de 'sessionKey' (começa com sk-ant-sid…) e cole abaixo. "
            "Fica salvo só neste PC, criptografado com sua conta do Windows.")
        txt = tk.Text(w, height=3, width=60, bg=CARD, fg=TXT, insertbackground=TXT, relief="flat",
                      font=("Consolas", 9), wrap="char")
        txt.pack(fill="x", pady=4)
        txt.insert("1.0", self.cfg.get("claude_cookie", ""))

        v_cc = tk.BooleanVar(value=self.cfg.get("usar_claude_code", True))
        tk.Checkbutton(w, text="Sem cookie, usar o login do Claude Code (se instalado)", variable=v_cc,
                       bg=BG, fg=TXT, selectcolor=CARD, activebackground=BG, activeforeground=TXT,
                       font=(FONTE, 9)).pack(anchor="w")

        rot("Atualizar a cada (minutos)")
        v_int = tk.StringVar(value=str(self.cfg.get("intervalo_min", 3)))
        ttk.Spinbox(w, from_=2, to=60, textvariable=v_int, width=6).pack(anchor="w", pady=4)

        rot("Avisar quando restar (%)", "Separe por vírgula. Você também é avisado quando um limite zerado voltar.")
        v_al = tk.StringVar(value=", ".join(str(x) for x in self.cfg.get("alertas", [20, 5])))
        ttk.Entry(w, textvariable=v_al, width=20).pack(anchor="w", pady=4)

        v_tempo = tk.BooleanVar(value=self.cfg.get("rastrear_tempo", True))
        v_ini = tk.BooleanVar(value=self.cfg.get("iniciar_com_windows", False))
        for texto, var in (("Rastrear tempo de uso (Claude, ChatGPT, Gemini, Antigravity)", v_tempo),
                           ("Iniciar junto com o Windows", v_ini)):
            tk.Checkbutton(w, text=texto, variable=var, bg=BG, fg=TXT, selectcolor=CARD, activebackground=BG,
                           activeforeground=TXT, font=(FONTE, 9)).pack(anchor="w", pady=(8, 0))

        def salvar() -> None:
            try:
                al = validar_alertas(v_al.get())
            except ValueError as e:
                if str(e) == "fora_da_faixa":
                    messagebox.showerror("Configurações", "Alertas: informe porcentagens entre 1 e 99.", parent=w)
                else:
                    messagebox.showerror("Configurações", "Alertas: use números separados por vírgula.", parent=w)
                return
            try:
                intervalo = max(2, min(60, int(v_int.get())))
            except ValueError:
                intervalo = 3
            self.cfg.update({
                "claude_cookie": txt.get("1.0", "end").strip(),
                "usar_claude_code": v_cc.get(),
                "intervalo_min": intervalo,
                "alertas": al,
                "rastrear_tempo": v_tempo.get(),
                "iniciar_com_windows": v_ini.get(),
            })
            N.salvar_config(self.cfg)
            try:
                N.definir_inicio_automatico(v_ini.get(), Path(__file__).resolve())
            except Exception as e:  # noqa: BLE001
                messagebox.showwarning("Configurações", f"Não consegui ajustar o início automático: {e}", parent=w)
            if v_tempo.get():
                self.tempo.ativo.set()
            else:
                self.tempo.ativo.clear()
            w.destroy()
            self.atualizar()

        bt = tk.Frame(w, bg=BG)
        bt.pack(fill="x", pady=(16, 0))
        ttk.Button(bt, text="Salvar", command=salvar).pack(side="right")
        ttk.Button(bt, text="Cancelar", command=w.destroy).pack(side="right", padx=6)

    def rodar(self) -> None:
        self.root.mainloop()


def instancia_unica() -> bool:
    """Evita abrir duas cópias (mutex nomeado do Windows)."""
    if not N.IS_WINDOWS:
        return True
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\MonitorIA_mutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if not instancia_unica():
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo(APP_NOME, f"O {APP_NOME} já está aberto (veja o ícone na bandeja).")
        return
    if N.IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            # faz a barra de tarefas usar o ícone do app em vez do ícone do Python
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OrdModding.AITimeTracker")
        except Exception:  # noqa: BLE001
            pass
    log.info("Iniciando %s %s", APP_NOME, APP_VERSAO)
    try:
        App().rodar()
    except Exception:
        log.exception("Erro fatal")
        raise


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
