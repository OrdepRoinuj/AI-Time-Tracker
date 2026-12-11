"""
Monitor de IA - núcleo (coleta de dados, parsing, rastreio de tempo).

Fontes (todas NÃO oficiais, podem mudar sem aviso):
  * Claude:      claude.ai/api/organizations/<org>/usage  (cookie sessionKey)
                 ou api.anthropic.com/api/oauth/usage      (token do Claude Code)
  * Antigravity: language server local (127.0.0.1) -> RetrieveUserQuotaSummary
  * Gemini app:  sem medidor público -> apenas tempo de uso (janela ativa)
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("monitor_ia")

IS_WINDOWS = sys.platform == "win32"
APP_VERSAO = "v0.1.0-beta.1"

# ----------------------------------------------------------------------------
# Pastas e configuração
# ----------------------------------------------------------------------------

def app_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / "MonitorIA"
    d.mkdir(parents=True, exist_ok=True)
    return d


DEFAULT_CONFIG: dict[str, Any] = {
    "claude_cookie": "",          # guardado criptografado (DPAPI) no Windows
    "usar_claude_code": True,     # tenta o token do Claude Code se não houver cookie
    "intervalo_min": 3,           # minutos entre atualizações
    "alertas": [20, 5],           # % restante que dispara aviso
    "rastrear_tempo": True,
    "iniciar_com_windows": False,
    "ativos": {"claude": True, "gemini": True, "chatgpt": True, "antigravity": True},
}

# chave -> (nome do card, nome no rastreio de tempo)
SERVICOS_APP = {
    "claude": ("Claude (app / web / Claude Code)", "Claude"),
    "gemini": ("Gemini (app / web)", "Gemini"),
    "chatgpt": ("ChatGPT / Codex", "ChatGPT"),
    "antigravity": ("Antigravity IDE", "Antigravity"),
}


def chave_servico(nome: str) -> str | None:
    """Acha a chave (claude/gemini/chatgpt/antigravity) pelo nome do card ou do app no rastreio."""
    low = nome.lower()
    for k in SERVICOS_APP:
        if low.startswith(k):
            return k
    return None


# --- DPAPI (criptografia do usuário do Windows) ----------------------------

def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI falhou")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def proteger(texto: str) -> str:
    if not texto:
        return ""
    if IS_WINDOWS:
        try:
            return "dpapi:" + base64.b64encode(_dpapi(texto.encode(), True)).decode()
        except OSError:
            pass
    return "b64:" + base64.b64encode(texto.encode()).decode()


def desproteger(valor: str) -> str:
    if not valor:
        return ""
    try:
        if valor.startswith("dpapi:") and IS_WINDOWS:
            return _dpapi(base64.b64decode(valor[6:]), False).decode()
        if valor.startswith("b64:"):
            return base64.b64decode(valor[4:]).decode()
    except Exception:  # noqa: BLE001
        log.warning("Não foi possível ler o cookie salvo")
        return ""
    return valor


def carregar_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    p = app_dir() / "config.json"
    if p.exists():
        try:
            cfg.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            log.exception("config.json inválido; usando padrão")
    cfg["claude_cookie"] = desproteger(cfg.get("claude_cookie", ""))
    ativos = dict(DEFAULT_CONFIG["ativos"])
    if isinstance(cfg.get("ativos"), dict):
        ativos.update({k: bool(v) for k, v in cfg["ativos"].items() if k in ativos})
    cfg["ativos"] = ativos
    return cfg


def _escrever_atomico(caminho: Path, conteudo: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.parent / f"{caminho.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        tmp.write_text(conteudo, encoding="utf-8")
        os.replace(tmp, caminho)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def salvar_config(cfg: dict[str, Any]) -> None:
    data = dict(cfg)
    data["claude_cookie"] = proteger(cfg.get("claude_cookie", ""))
    _escrever_atomico(app_dir() / "config.json", json.dumps(data, indent=2, ensure_ascii=False))


# ----------------------------------------------------------------------------
# Modelo de dados comum
# ----------------------------------------------------------------------------

@dataclass
class Janela:
    """Uma janela de limite (5h, semanal...). Sempre em % RESTANTE."""
    nome: str
    restante: float | None          # 0..100
    reseta_em: datetime | None = None


@dataclass
class Grupo:
    nome: str
    janelas: list[Janela] = field(default_factory=list)

    @property
    def disponivel(self) -> float | None:
        vals = [j.restante for j in self.janelas if j.restante is not None]
        return min(vals) if vals else None

    @property
    def libera_em(self) -> datetime | None:
        """Quando volta, se está bloqueado (alguma janela em 0)."""
        bloq = [j.reseta_em for j in self.janelas if j.restante is not None and j.restante <= 0 and j.reseta_em]
        return max(bloq) if bloq else None


@dataclass
class Servico:
    nome: str
    grupos: list[Grupo] = field(default_factory=list)
    erro: str | None = None
    info: str | None = None
    atualizado: datetime | None = None
    bruto: Any = None                # resposta crua (para diagnóstico)
    desativado: bool = False         # monitoramento desligado pelo usuário


# ----------------------------------------------------------------------------
# Utilitários
# ----------------------------------------------------------------------------

def parse_iso(s: Any) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    s = s.strip().replace("Z", "+00:00")
    m = re.match(r"^(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)$", s)
    if m:
        frac = (m.group(2) or "")[:7]  # no máx. 6 dígitos
        s = m.group(1) + frac + m.group(3)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if dt.year <= 1970:
        return None
    return dt


def agora() -> datetime:
    return datetime.now(timezone.utc)


def formatar_duracao(dt: datetime | None, ref: datetime | None = None) -> str:
    if dt is None:
        return "—"
    seg = int((dt - (ref or agora())).total_seconds())
    if seg <= 0:
        return "agora"
    d, r = divmod(seg, 86400)
    h, r = divmod(r, 3600)
    m = max(1, r // 60) if (d == 0 and h == 0) else r // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}min"
    return f"{m} min"


def formatar_hora_local(dt: datetime | None) -> str:
    if dt is None:
        return ""
    loc = dt.astimezone()
    hoje = datetime.now().astimezone().date()
    dias = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
    if loc.date() == hoje:
        return f"hoje {loc:%H:%M}"
    if loc.date() == hoje + timedelta(days=1):
        return f"amanhã {loc:%H:%M}"
    return f"{dias[loc.weekday()]} {loc:%d/%m %H:%M}"


def _http_session(navegador: bool = False):
    """curl_cffi imita o Chrome (passa melhor pelo Cloudflare do claude.ai)."""
    if navegador:
        try:
            from curl_cffi import requests as creq  # type: ignore
            return creq.Session(impersonate="chrome")
        except Exception:  # noqa: BLE001
            pass
    import requests
    return requests.Session()


# ----------------------------------------------------------------------------
# CLAUDE
# ----------------------------------------------------------------------------

CLAUDE_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

NOMES_JANELA_CLAUDE = {
    "five_hour": "Sessão (5 horas)",
    "seven_day": "Semanal",
    "seven_day_opus": "Semanal · Opus",
    "seven_day_sonnet": "Semanal · Sonnet",
}


def parse_claude_usage(data: dict[str, Any]) -> list[Janela]:
    """Converte a resposta de /usage (claude.ai ou oauth) em janelas."""
    janelas: list[Janela] = []
    vistos: set[str] = set()

    def add(nome: str, util: Any, reset: Any) -> None:
        if not isinstance(util, (int, float)):
            return
        janelas.append(Janela(nome, max(0.0, min(100.0, 100.0 - float(util))), parse_iso(reset)))

    for key in ("five_hour", "seven_day"):
        blk = data.get(key)
        if isinstance(blk, dict):
            add(NOMES_JANELA_CLAUDE[key], blk.get("utilization"), blk.get("resets_at"))
            vistos.add(key)

    # limites por modelo no array "limits" (formato mais novo)
    modelos_limits: set[str] = set()
    for item in data.get("limits") or []:
        if not isinstance(item, dict):
            continue
        model = ((item.get("scope") or {}).get("model") or {}).get("display_name")
        if not model:
            continue
        pct = item.get("percent", item.get("utilization"))
        add(f"Semanal · {model}", pct, item.get("resets_at"))
        modelos_limits.add(model.lower())

    # chaves seven_day_<modelo> / five_hour_<modelo> (só as preenchidas)
    for key, blk in data.items():
        if key in vistos or not isinstance(blk, dict):
            continue
        if not (key.startswith("seven_day_") or key.startswith("five_hour_")):
            continue
        sufixo = key.split("_", 2)[-1]
        if sufixo in ("oauth_apps", "cowork") or sufixo.lower() in modelos_limits:
            continue
        util = blk.get("utilization")
        if util is None:
            continue
        nome = NOMES_JANELA_CLAUDE.get(key) or (
            ("Semanal · " if key.startswith("seven") else "5h · ") + sufixo.replace("_", " ").title())
        add(nome, util, blk.get("resets_at"))
    return janelas


def _cookie_header(cookie: str) -> str:
    cookie = cookie.strip()
    if cookie.lower().startswith("cookie:"):
        cookie = cookie[7:].strip()
    if "=" not in cookie:
        cookie = f"sessionKey={cookie}"
    return cookie


def _org_do_cookie(cookie: str) -> str | None:
    m = re.search(r"lastActiveOrg=([0-9a-f-]{36})", cookie)
    return m.group(1) if m else None


def buscar_claude_cookie(cookie: str) -> Servico:
    srv = Servico("Claude (app / web / Claude Code)")
    cookie = _cookie_header(cookie)
    s = _http_session(navegador=True)
    headers = {
        "Cookie": cookie,
        "Accept": "application/json",
        "User-Agent": CLAUDE_UA,
        "Origin": "https://claude.ai",
        "Referer": "https://claude.ai/settings/usage",
        "anthropic-client-platform": "web_claude_ai",
    }
    org = _org_do_cookie(cookie)
    if not org:
        r = s.get("https://claude.ai/api/organizations", headers=headers, timeout=15)
        if r.status_code in (401, 403):
            srv.erro = (f"claude.ai recusou o cookie (HTTP {r.status_code}). "
                        "Ele pode ter expirado: cole um novo em Configurações.")
            return srv
        r.raise_for_status()
        orgs = r.json()
        if not isinstance(orgs, list) or not orgs:
            srv.erro = "Nenhuma organização encontrada para esse cookie."
            return srv
        chat = [o for o in orgs if "chat" in (o.get("capabilities") or [])]
        org = (chat or orgs)[0].get("uuid")
    r = s.get(f"https://claude.ai/api/organizations/{org}/usage", headers=headers, timeout=15)
    if r.status_code in (401, 403):
        srv.erro = (f"claude.ai recusou o pedido (HTTP {r.status_code}). "
                    "Cookie expirado ou bloqueio do Cloudflare.")
        return srv
    r.raise_for_status()
    data = r.json()
    srv.bruto = data
    srv.grupos = [Grupo("Plano Claude", parse_claude_usage(data))]
    srv.info = "Fonte: claude.ai (cookie)"
    return srv


def ler_token_claude_code() -> tuple[str | None, str | None]:
    """Lê ~/.claude/.credentials.json. Retorna (token, erro)."""
    env = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if env:
        return env, None
    p = Path.home() / ".claude" / ".credentials.json"
    if not p.exists():
        return None, "Claude Code não encontrado neste PC"
    try:
        d = json.loads(p.read_text(encoding="utf-8")).get("claudeAiOauth") or {}
    except Exception:  # noqa: BLE001
        return None, "Não foi possível ler as credenciais do Claude Code"
    tok = d.get("accessToken")
    exp = d.get("expiresAt")
    if not tok:
        return None, "Claude Code sem login"
    if isinstance(exp, (int, float)) and exp / 1000 < time.time():
        return None, "Token do Claude Code expirou: abra o Claude Code uma vez para renová-lo"
    return tok, None


def buscar_claude_code(token: str) -> Servico:
    srv = Servico("Claude (app / web / Claude Code)")
    import requests
    r = requests.get(
        "https://api.anthropic.com/api/oauth/usage",
        headers={"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20",
                 "Content-Type": "application/json"},
        timeout=15,
    )
    if r.status_code in (401, 403):
        srv.erro = f"Token do Claude Code recusado (HTTP {r.status_code})"
        return srv
    if r.status_code == 429:
        srv.erro = "Muitas consultas: aguardando alguns minutos"
        return srv
    r.raise_for_status()
    data = r.json()
    srv.bruto = data
    srv.grupos = [Grupo("Plano Claude", parse_claude_usage(data))]
    srv.info = "Fonte: token do Claude Code"
    return srv


def buscar_claude(cfg: dict[str, Any]) -> Servico:
    try:
        if cfg.get("claude_cookie"):
            return buscar_claude_cookie(cfg["claude_cookie"])
        if cfg.get("usar_claude_code", True):
            tok, err = ler_token_claude_code()
            if tok:
                return buscar_claude_code(tok)
            return Servico("Claude (app / web / Claude Code)",
                           erro=f"Configure o cookie do claude.ai em Configurações. ({err})")
        return Servico("Claude (app / web / Claude Code)",
                       erro="Configure o cookie do claude.ai em Configurações.")
    except Exception as e:  # noqa: BLE001
        log.exception("Erro Claude")
        return Servico("Claude (app / web / Claude Code)", erro=f"Falha ao consultar: {e}")


# ----------------------------------------------------------------------------
# ANTIGRAVITY
# ----------------------------------------------------------------------------

AG_PROCESSOS = ["agy.exe", "language_server_windows_x64.exe", "language_server_windows_arm.exe"]
AG_PROCESSOS_SET = {n.lower() for n in AG_PROCESSOS}
AG_META = {"metadata": {"ideName": "antigravity", "extensionName": "antigravity", "locale": "en"}}
AG_BASE = "/exa.language_server_pb.LanguageServerService/"


@dataclass
class AgCandidato:
    pid: int
    porta: int
    csrf: str
    hub: bool


def _eh_antigravity(cmd: str) -> bool:
    low = cmd.lower()
    return "antigravity" in low or ("agy" in low and "--hub" in low)


def resolver_csrf(pid: int, cmd: str, home: Path | None = None) -> str | None:
    m = re.search(r"--csrf_token[=\s]+([a-zA-Z0-9-]+)", cmd, re.I)
    if m:
        return m.group(1)
    hub = re.search(r"--hub-port[=\s]+(\d+)", cmd, re.I)
    if not hub:
        return None
    f = (home or Path.home()) / ".gemini" / "antigravity" / "daemon" / f"hub_{hub.group(1)}.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("pid") == pid and re.fullmatch(r"[a-zA-Z0-9-]+", str(d.get("csrfToken", ""))):
            return d["csrfToken"]
    except Exception:  # noqa: BLE001
        pass
    return None


def parse_processos_ag(saida_json: str, home: Path | None = None) -> list[AgCandidato]:
    txt = saida_json.strip()
    if not txt:
        return []
    try:
        data = json.loads(txt)
    except json.JSONDecodeError:
        return []
    itens = data if isinstance(data, list) else [data]
    out: list[AgCandidato] = []
    for it in itens:
        pid, cmd = it.get("ProcessId"), it.get("CommandLine") or ""
        if not pid or not cmd or not _eh_antigravity(cmd):
            continue
        csrf = resolver_csrf(int(pid), cmd, home)
        if not csrf:
            continue
        pm = re.search(r"--(?:extension_server_port|hub-port)[=\s]+(\d+)", cmd, re.I)
        out.append(AgCandidato(int(pid), int(pm.group(1)) if pm else 0, csrf,
                               bool(re.search(r"(?:^|\s)--hub(?:\s|=|$)", cmd, re.I))))
    return out


def _candidatos_ag_psutil(home: Path | None = None) -> list[AgCandidato]:
    import psutil

    out: list[AgCandidato] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            info = proc.info
            nome = (info.get("name") or "").lower()
            if nome not in AG_PROCESSOS_SET:
                continue
            pid = info.get("pid")
            cmdline = info.get("cmdline")
            if not pid or not cmdline:
                continue
            cmd = " ".join(cmdline) if isinstance(cmdline, (list, tuple)) else str(cmdline)
            if not _eh_antigravity(cmd):
                continue
            csrf = resolver_csrf(int(pid), cmd, home)
            if not csrf:
                continue
            pm = re.search(r"--(?:extension_server_port|hub-port)[=\s]+(\d+)", cmd, re.I)
            out.append(AgCandidato(
                int(pid),
                int(pm.group(1)) if pm else 0,
                csrf,
                bool(re.search(r"(?:^|\s)--hub(?:\s|=|$)", cmd, re.I)),
            ))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return out


def _portas_do_pid(pid: int) -> list[int]:
    import psutil

    try:
        proc = psutil.Process(pid)
        conn_fn = getattr(proc, "net_connections", None) or proc.connections
        conns = conn_fn(kind="tcp")
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError, RuntimeError):
        return []
    portas: set[int] = set()
    for c in conns:
        if not c.laddr:
            continue
        if c.status == psutil.CONN_LISTEN or (c.laddr.ip in ("127.0.0.1", "::1") and not c.raddr):
            if isinstance(c.laddr.port, int):
                portas.add(c.laddr.port)
    return sorted(portas)


class AntigravityCliente:
    def __init__(self) -> None:
        self.conexao: tuple[int, str, bool] | None = None  # porta, csrf, tls

    def _post(self, porta: int, csrf: str, tls: bool, metodo: str, timeout: float = 6):
        import requests
        import urllib3
        urllib3.disable_warnings()
        url = f"{'https' if tls else 'http'}://127.0.0.1:{porta}{AG_BASE}{metodo}"
        return requests.post(url, json=AG_META, timeout=timeout, verify=False,  # certificado local autoassinado
                             headers={"X-Codeium-Csrf-Token": csrf, "Connect-Protocol-Version": "1"})

    def _testar(self, porta: int, csrf: str, tls: bool) -> bool:
        try:
            r = self._post(porta, csrf, tls, "GetUserStatus", timeout=3)
            return r.ok and isinstance(r.json().get("userStatus"), dict)
        except Exception:  # noqa: BLE001
            return False

    def conectar(self) -> str | None:
        if not IS_WINDOWS:
            return "Detecção do Antigravity só funciona no Windows"
        cands = _candidatos_ag_psutil()
        if not cands:
            return "Antigravity não está aberto"
        for c in cands:
            portas = _portas_do_pid(c.pid)
            if c.porta:
                portas = [c.porta] + [p for p in portas if p != c.porta]
            for p in portas:
                for tls in ([False, True] if c.hub else [True, False]):
                    if self._testar(p, c.csrf, tls):
                        self.conexao = (p, c.csrf, tls)
                        return None
        return "Antigravity aberto, mas o servidor local não respondeu"

    def buscar(self) -> Servico:
        srv = Servico("Antigravity IDE")
        try:
            if self.conexao is None:
                err = self.conectar()
                if err:
                    srv.erro = err
                    return srv
            porta, csrf, tls = self.conexao  # type: ignore[misc]
            try:
                st = self._post(porta, csrf, tls, "GetUserStatus")
                st.raise_for_status()
            except Exception:  # noqa: BLE001
                self.conexao = None          # IDE reiniciou: reconecta uma vez
                err = self.conectar()
                if err:
                    srv.erro = err
                    return srv
                porta, csrf, tls = self.conexao  # type: ignore[misc]
                st = self._post(porta, csrf, tls, "GetUserStatus")
                st.raise_for_status()
            status = st.json()
            resumo = None
            try:
                rq = self._post(porta, csrf, tls, "RetrieveUserQuotaSummary")
                if rq.ok:
                    resumo = rq.json()
            except Exception:  # noqa: BLE001
                pass
            srv.bruto = {"GetUserStatus": status, "RetrieveUserQuotaSummary": resumo}
            srv.grupos = parse_antigravity(status, resumo)
            plano = (((status.get("userStatus") or {}).get("planStatus") or {}).get("planInfo") or {}).get("planName")
            srv.info = f"Plano: {plano}" if plano else None
            if not srv.grupos:
                srv.erro = "Antigravity respondeu, mas sem dados de cota"
        except Exception as e:  # noqa: BLE001
            log.exception("Erro Antigravity")
            srv.erro = f"Falha ao consultar: {e}"
        return srv


def _nome_janela_ag(window: str, display: str) -> str:
    w = (window or "").lower()
    if w in ("5h", "five_hour", "fivehour") or "5" in w and "h" in w:
        return "Limite de 5 horas"
    if w in ("weekly", "7d", "week", "seven_day"):
        return "Limite semanal"
    return display or window or "Limite"


def _fracao(b: dict[str, Any]) -> float | None:
    raw = b.get("remainingFraction", b.get("remaining_fraction"))
    if raw is not None:
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None
    # proto3 omite 0: com resetTime válido = esgotado; sem resetTime = cheio
    rt = b.get("resetTime") or b.get("reset_time")
    return 0.0 if parse_iso(rt) else 1.0


def parse_antigravity(status: dict[str, Any], resumo: dict[str, Any] | None) -> list[Grupo]:
    grupos: list[Grupo] = []
    for g in ((resumo or {}).get("response") or {}).get("groups") or []:
        nome = g.get("displayName") or g.get("display_name") or "Grupo"
        jan = []
        for b in g.get("buckets") or []:
            fr = _fracao(b)
            jan.append(Janela(
                _nome_janela_ag(b.get("window", ""), b.get("displayName") or b.get("display_name") or ""),
                None if fr is None else round(fr * 100, 1),
                parse_iso(b.get("resetTime") or b.get("reset_time")),
            ))
        # 5h primeiro, depois semanal
        jan.sort(key=lambda j: 0 if "5" in j.nome else 1)
        if jan:
            grupos.append(Grupo(nome, jan))
    if grupos:
        return grupos

    # Fallback: cota por modelo (versões antigas)
    modelos = ((status.get("userStatus") or {}).get("cascadeModelConfigData") or {}).get("clientModelConfigs") or []
    for m in modelos:
        q = m.get("quotaInfo") or m.get("quota_info")
        if not q:
            continue
        fr = _fracao(q)
        grupos.append(Grupo(m.get("label") or "Modelo", [Janela(
            "Cota", None if fr is None else round(fr * 100, 1),
            parse_iso(q.get("resetTime") or q.get("reset_time")))]))
    return grupos


# ----------------------------------------------------------------------------
# GEMINI (app / web) — dados enviados pela extensão do navegador
# ----------------------------------------------------------------------------

GEMINI_PORTA = 47823
NOME_GEMINI = "Gemini (app / web)"


def parse_gemini(d: dict[str, Any] | None, ref: datetime | None = None) -> Servico:
    srv = Servico(NOME_GEMINI)
    if not d:
        srv.erro = ("Sem dados ainda. Instale a extensão 'Monitor de IA - Gemini' no Chrome/Edge "
                    "(pasta extensao_gemini) e clique em 'Ler agora' nela.")
        return srv
    lido = parse_iso(d.get("lido_em"))
    if d.get("erro"):
        srv.erro = f"Extensão: {d['erro']}"
        return srv
    jan: list[Janela] = []
    for chave, nome in (("atual", "Uso atual (5 horas)"), ("semanal", "Semanal")):
        s = d.get(chave) or {}
        u = s.get("usado")
        if isinstance(u, (int, float)):
            reset = parse_iso(s.get("reset"))
            restante = max(0.0, min(100.0, 100.0 - float(u)))
            # se o reset já passou desde a leitura, a janela renovou
            if reset and reset <= (ref or agora()):
                restante, reset = 100.0, None
            jan.append(Janela(nome, restante, reset))
    if not jan:
        srv.erro = "A extensão enviou dados sem porcentagens"
        return srv
    srv.grupos = [Grupo("Plano Gemini", jan)]
    plano = d.get("plano")
    idade = ""
    if lido:
        mins = int(((ref or agora()) - lido).total_seconds() // 60)
        idade = "lido agora" if mins < 1 else f"lido há {formatar_tempo(mins * 60)}"
        if mins > 90:
            idade += " (desatualizado: o navegador está aberto?)"
    srv.info = " · ".join(x for x in (f"Plano {plano}" if plano else "", "Fonte: extensão do navegador", idade) if x)
    srv.atualizado = lido
    srv.bruto = d
    return srv


# ----------------------------------------------------------------------------
# CHATGPT / CODEX
# ----------------------------------------------------------------------------

NOME_CHATGPT = "ChatGPT / Codex"
ROTULO_GPT = {"5h": "Limite de 5 horas", "semanal": "Limite semanal", "mensal": "Limite mensal", "diario": "Limite diário"}


def _nome_por_duracao(seg: Any) -> str:
    try:
        s = float(seg)
    except (TypeError, ValueError):
        return "Limite"
    if s <= 6 * 3600:
        return "Limite de 5 horas" if s >= 4 * 3600 else f"Limite de {round(s / 3600)}h"
    if s <= 2 * 86400:
        return "Limite diário"
    if s <= 8 * 86400:
        return "Limite semanal"
    return "Limite mensal"


def _epoch(v: Any) -> datetime | None:
    if isinstance(v, (int, float)) and v > 0:
        if v > 1e12:  # milissegundos
            v = v / 1000
        return datetime.fromtimestamp(v, tz=timezone.utc)
    return parse_iso(v) if isinstance(v, str) else None


def parse_wham(data: dict[str, Any], ref: datetime | None = None) -> list[Janela]:
    """Resposta de chatgpt.com/backend-api/wham/usage (formato usado pelo Codex)."""
    ref = ref or agora()
    janelas: list[Janela] = []

    def add(w: Any, minutos: Any = None) -> None:
        if not isinstance(w, dict):
            return
        usado = w.get("used_percent", w.get("usedPercent"))
        if not isinstance(usado, (int, float)):
            return
        dur = w.get("limit_window_seconds", w.get("limitWindowSeconds"))
        if dur is None:
            mins = w.get("window_duration_mins", w.get("windowDurationMins", minutos))
            dur = mins * 60 if isinstance(mins, (int, float)) else None
        reset = _epoch(w.get("reset_at", w.get("resetAt", w.get("resets_at", w.get("resetsAt")))))
        if reset is None:
            depois = w.get("reset_after_seconds", w.get("resetAfterSeconds"))
            if isinstance(depois, (int, float)):
                reset = ref + timedelta(seconds=depois)
        janelas.append(Janela(_nome_por_duracao(dur), max(0.0, min(100.0, 100.0 - float(usado))), reset))

    rl = data.get("rate_limit") or data.get("rateLimit")
    if isinstance(rl, dict):
        add(rl.get("primary_window") or rl.get("primaryWindow") or rl.get("primary"))
        add(rl.get("secondary_window") or rl.get("secondaryWindow") or rl.get("secondary"))
    if not janelas:
        snap = data.get("rate_limits") or data.get("rateLimits")
        if isinstance(snap, dict):
            add(snap.get("primary"))
            add(snap.get("secondary"))
    janelas.sort(key=lambda j: {"Limite de 5 horas": 0, "Limite diário": 1, "Limite semanal": 2}.get(j.nome, 3))
    return janelas


def _jwt_exp(token: str) -> float | None:
    try:
        meio = token.split(".")[1]
        meio += "=" * (-len(meio) % 4)
        return float(json.loads(base64.urlsafe_b64decode(meio)).get("exp"))
    except Exception:  # noqa: BLE001
        return None


def ler_token_codex() -> tuple[str | None, str | None, str | None]:
    """(token, account_id, erro) a partir de ~/.codex/auth.json."""
    base = Path(os.environ["CODEX_HOME"]) if os.environ.get("CODEX_HOME") else Path.home() / ".codex"
    p = base / "auth.json"
    if not p.exists():
        return None, None, "Codex não encontrado neste PC"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None, None, "Não consegui ler o login do Codex"
    tok = (d.get("tokens") or {})
    access = (tok.get("access_token") or "").strip()
    if not access:
        if d.get("OPENAI_API_KEY"):
            return None, None, "Codex está usando chave de API (sem limites de plano)"
        return None, None, "Codex sem login do ChatGPT"
    exp = _jwt_exp(access)
    if exp and exp < time.time():
        return None, None, "Login do Codex expirou: abra o Codex uma vez para renovar"
    return access, (tok.get("account_id") or "").strip() or None, None


def buscar_codex(token: str, conta: str | None) -> Servico:
    import requests
    srv = Servico(NOME_CHATGPT)
    h = {"Authorization": f"Bearer {token}", "User-Agent": "codex-cli", "OAI-Product-Sku": "codex",
         "Accept": "application/json"}
    if conta:
        h["ChatGPT-Account-ID"] = conta
    r = requests.get("https://chatgpt.com/backend-api/wham/usage", headers=h, timeout=15)
    if r.status_code in (401, 403):
        srv.erro = f"Login do Codex recusado (HTTP {r.status_code}): abra o Codex para renovar"
        return srv
    if r.status_code == 429:
        srv.erro = "Muitas consultas ao ChatGPT: aguardando"
        return srv
    r.raise_for_status()
    data = r.json()
    srv.bruto = data
    jan = parse_wham(data)
    if not jan:
        srv.erro = "O ChatGPT respondeu, mas sem limites reconhecíveis (veja o Diagnóstico)"
        return srv
    srv.grupos = [Grupo("Plano ChatGPT", jan)]
    plano = data.get("plan_type") or data.get("planType")
    srv.info = " · ".join(x for x in (f"Plano {str(plano).title()}" if plano else "", "Fonte: login do Codex") if x)
    return srv


def parse_chatgpt_extensao(d: dict[str, Any] | None, ref: datetime | None = None) -> Servico:
    ref = ref or agora()
    srv = Servico(NOME_CHATGPT)
    if not d:
        srv.erro = "Sem dados: abra o Codex uma vez ou use a extensão do navegador (Ler agora)."
        return srv
    if d.get("erro"):
        srv.erro = f"Extensão: {d['erro']}"
        return srv
    jan: list[Janela] = []
    for j in d.get("janelas") or []:
        r = j.get("restante")
        if not isinstance(r, (int, float)):
            continue
        reset = parse_iso(j.get("reset"))
        restante = max(0.0, min(100.0, float(r)))
        if reset and reset <= ref:
            restante, reset = 100.0, None
        jan.append(Janela(ROTULO_GPT.get(j.get("janela"), j.get("titulo") or "Limite"), restante, reset))
    if not jan:
        srv.erro = "A extensão enviou dados sem porcentagens"
        return srv
    srv.grupos = [Grupo("Plano ChatGPT", jan)]
    lido = parse_iso(d.get("lido_em"))
    idade = ""
    if lido:
        mins = int((ref - lido).total_seconds() // 60)
        idade = "lido agora" if mins < 1 else f"lido há {formatar_tempo(mins * 60)}"
        if mins > 90:
            idade += " (desatualizado)"
    plano = d.get("plano")
    srv.info = " · ".join(x for x in (plano or "", "Fonte: extensão do navegador", idade) if x)
    srv.bruto = d
    return srv


AVISO_GPT = "Vale para Codex, Work e agentes; conversas de chat não entram nesse limite."


def buscar_chatgpt(dados_extensao: dict[str, Any] | None) -> Servico:
    erro_codex = None
    try:
        tok, conta, erro_codex = ler_token_codex()
        if tok:
            s = buscar_codex(tok, conta)
            if not s.erro:
                s.info = (s.info or "") + " · " + AVISO_GPT
                return s
            erro_codex = s.erro
    except Exception as e:  # noqa: BLE001
        log.exception("Erro Codex")
        erro_codex = f"Falha ao consultar via Codex: {e}"
    s = parse_chatgpt_extensao(dados_extensao)
    if s.grupos:
        s.info = (s.info or "") + " · " + AVISO_GPT
    elif erro_codex and not dados_extensao:
        s.erro = f"{erro_codex}. Alternativa: extensão do navegador (Ler agora)."
    return s


# ----------------------------------------------------------------------------
# Receptor da extensão do navegador (Gemini e ChatGPT)
# ----------------------------------------------------------------------------

class ReceptorExtensao:
    """Servidor mínimo em 127.0.0.1 que recebe os dados da extensão (POST /gemini e /chatgpt)."""

    SERVICOS = ("gemini", "chatgpt")

    def __init__(self, pasta: Path | None = None, porta: int = GEMINI_PORTA,
                 ao_receber: Callable[[str, dict[str, Any]], None] | None = None,
                 precisa: Callable[[], dict[str, bool]] | None = None) -> None:
        self.pasta = pasta or app_dir()
        self.precisa = precisa          # diz à extensão quais páginas ela deve ler
        self.porta = porta
        self.ao_receber = ao_receber
        self._lock = threading.Lock()
        self.ultimo: dict[str, dict[str, Any] | None] = {}
        self.erro: str | None = None
        self._srv = None
        for s in self.SERVICOS:
            f = self.pasta / f"{s}.json"
            try:
                self.ultimo[s] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
            except Exception:  # noqa: BLE001
                self.ultimo[s] = None

    def receber(self, servico: str, d: dict[str, Any]) -> None:
        with self._lock:
            anterior = self.ultimo.get(servico)
            # erro novo não apaga a última leitura boa: guarda junto como aviso
            if d.get("erro") and anterior and not anterior.get("erro"):
                bom = dict(anterior)
                bom["aviso"] = d["erro"]
                d = bom
            self.ultimo[servico] = d
            try:
                _escrever_atomico(self.pasta / f"{servico}.json", json.dumps(d, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                log.exception("Falha ao salvar %s.json", servico)
        if self.ao_receber:
            self.ao_receber(servico, d)

    def _aviso(self, servico: str, s: Servico, u: dict[str, Any] | None) -> Servico:
        if u and u.get("aviso") and s.grupos and "extensão" in (s.info or ""):
            s.info = (s.info or "") + f" · ⚠ {u['aviso']}"
        if self.erro and not s.grupos and not u:
            s.erro = self.erro
        return s

    def gemini(self) -> Servico:
        with self._lock:
            u = self.ultimo.get("gemini")
        return self._aviso("gemini", parse_gemini(u), u)

    def chatgpt(self) -> Servico:
        with self._lock:
            u = self.ultimo.get("chatgpt")
        return self._aviso("chatgpt", buscar_chatgpt(u), u)

    def iniciar(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        rec = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def _ok(self, code: int = 200, body: bytes = b'{"ok":true}') -> None:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == "/ping":
                    return self._ok()
                if self.path.split("?")[0] == "/precisa":
                    try:
                        d = rec.precisa() if rec.precisa else {s: True for s in rec.SERVICOS}
                    except Exception:  # noqa: BLE001
                        d = {s: True for s in rec.SERVICOS}
                    return self._ok(200, json.dumps(d).encode())
                self._ok(404, b"{}")

            def do_POST(self) -> None:
                origem = self.headers.get("Origin") or ""
                # só aceita extensões do navegador (ou chamadas sem Origin, ex.: testes locais)
                if origem and not origem.startswith(("chrome-extension://", "moz-extension://", "edge-extension://")):
                    return self._ok(403, b"{}")
                servico = self.path.strip("/").split("?")[0]
                if servico not in rec.SERVICOS:
                    return self._ok(404, b"{}")
                try:
                    n = min(int(self.headers.get("Content-Length") or 0), 100_000)
                    d = json.loads(self.rfile.read(n) or b"{}")
                    if not isinstance(d, dict):
                        raise ValueError
                except Exception:  # noqa: BLE001
                    return self._ok(400, b"{}")
                rec.receber(servico, d)
                self._ok()

        try:
            self._srv = ThreadingHTTPServer(("127.0.0.1", self.porta), H)
        except OSError as e:
            self.erro = f"Porta {self.porta} ocupada; a extensão não consegue falar com o app ({e})"
            log.warning(self.erro)
            return
        threading.Thread(target=self._srv.serve_forever, daemon=True, name="receptor").start()

    def parar(self) -> None:
        if self._srv:
            self._srv.shutdown()


# ----------------------------------------------------------------------------
# Recomendação
# ----------------------------------------------------------------------------

def recomendacao(claude: Servico | None, ag: Servico | None) -> str:
    """Diz onde usar modelos Claude agora."""
    opcoes: list[tuple[str, Grupo]] = []
    if claude and not claude.erro:
        opcoes += [("Claude Desktop", g) for g in claude.grupos]
    if ag and not ag.erro:
        opcoes += [("Antigravity", g) for g in ag.grupos if "claude" in g.nome.lower()]
    if not opcoes:
        return ""
    livres = [(n, g) for n, g in opcoes if (g.disponivel or 0) > 0]
    if livres:
        n, g = max(livres, key=lambda x: x[1].disponivel or 0)
        txt = f"Para usar Claude agora: {n} ({g.disponivel:.0f}% livre)."
        bloq = [(bn, bg) for bn, bg in opcoes if (bg.disponivel or 0) <= 0 and bg.libera_em]
        for bn, bg in bloq:
            txt += f" {bn} volta em {formatar_duracao(bg.libera_em)}."
        return txt
    prox = min((g.libera_em for _, g in opcoes if g.libera_em), default=None)
    return f"Todos os limites de Claude esgotados. O primeiro volta em {formatar_duracao(prox)}." if prox else ""


def recomendacao_chatgpt(gpt: Servico | None) -> str:
    if not gpt or gpt.erro or not gpt.grupos:
        return ""
    g = gpt.grupos[0]
    if (g.disponivel or 0) <= 0 and g.libera_em:
        return f"ChatGPT/Codex esgotado: volta em {formatar_duracao(g.libera_em)}."
    return ""


def recomendacao_gemini(gem: Servico | None, ag: Servico | None) -> str:
    """Diz onde usar Gemini agora (app/web x Antigravity)."""
    opcoes: list[tuple[str, Grupo]] = []
    if gem and not gem.erro:
        opcoes += [("app/web do Gemini", g) for g in gem.grupos]
    if ag and not ag.erro:
        opcoes += [("Antigravity", g) for g in ag.grupos if "gemini" in g.nome.lower()]
    if not opcoes:
        return ""
    livres = [(n, g) for n, g in opcoes if (g.disponivel or 0) > 0]
    if livres:
        n, g = max(livres, key=lambda x: x[1].disponivel or 0)
        return f"Para usar Gemini agora: {n} ({g.disponivel:.0f}% livre)."
    prox = min((g.libera_em for _, g in opcoes if g.libera_em), default=None)
    return f"Gemini esgotado em todos os lugares. Volta em {formatar_duracao(prox)}." if prox else ""


# ----------------------------------------------------------------------------
# Alertas
# ----------------------------------------------------------------------------

class Alertas:
    def __init__(self) -> None:
        self.ultimo: dict[str, float] = {}

    def verificar(self, servicos: list[Servico], limiares: list[int]) -> list[tuple[str, str]]:
        msgs: list[tuple[str, str]] = []
        for s in servicos:
            if s.erro:
                continue
            for g in s.grupos:
                for j in g.janelas:
                    if j.restante is None:
                        continue
                    k = f"{s.nome}|{g.nome}|{j.nome}"
                    antes = self.ultimo.get(k)
                    self.ultimo[k] = j.restante
                    if antes is None:
                        continue
                    titulo = s.nome.split(" (")[0]
                    if antes <= 0 < j.restante:
                        msgs.append((f"{titulo} liberado", f"{g.nome} · {j.nome}: {j.restante:.0f}% disponível"))
                        continue
                    for lim in sorted(limiares):
                        if antes > lim >= j.restante:
                            extra = f" Volta em {formatar_duracao(j.reseta_em)}." if j.reseta_em else ""
                            if j.restante <= 0:
                                msgs.append((f"{titulo}: limite atingido", f"{g.nome} · {j.nome} esgotado.{extra}"))
                            else:
                                msgs.append((f"{titulo}: {j.restante:.0f}% restante", f"{g.nome} · {j.nome}.{extra}"))
                            break
        return msgs


# ----------------------------------------------------------------------------
# Rastreio de tempo de uso (janela ativa)
# ----------------------------------------------------------------------------

NAVEGADORES = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
               "vivaldi.exe", "arc.exe", "zen.exe"}


def classificar_janela(processo: str, titulo: str) -> str | None:
    p = (processo or "").lower()
    t = (titulo or "").strip()
    tl = t.lower()
    if p == "claude.exe":
        return "Claude"
    if "antigravity" in p or p == "agy.exe":
        return "Antigravity"
    if "gemini" in p:
        return "Gemini"
    if p in ("chatgpt.exe", "codex.exe") or "chatgpt" in p:
        return "ChatGPT"
    if p not in NAVEGADORES and re.search(r"[\-–|]\s*antigravity(\s+ide)?\s*$", tl):
        return "Antigravity"
    if p in NAVEGADORES:
        if re.search(r"(^|[\s\-–|])gemini($|[\s\-–|])", tl) or "gemini.google.com" in tl:
            return "Gemini"
        if re.search(r"[\-–|]\s*claude(\s*[\-–|].*)?$", tl) or tl == "claude" or "claude.ai" in tl:
            return "Claude"
        if re.search(r"(^|[\s\-–|])chatgpt($|[\s\-–|])", tl) or "chatgpt.com" in tl:
            return "ChatGPT"
    return None


def _janela_ativa() -> tuple[str, str]:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    nome = ""
    try:
        import psutil
        nome = psutil.Process(pid.value).name()
    except Exception:  # noqa: BLE001
        pass
    return nome, buf.value


def _segundos_ocioso() -> float:
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    get_tick64 = ctypes.windll.kernel32.GetTickCount64
    get_tick64.restype = ctypes.c_uint64
    agora_32 = get_tick64() & 0xFFFFFFFF
    decorrido_ms = (agora_32 - li.dwTime) & 0xFFFFFFFF
    return decorrido_ms / 1000.0


class RastreadorTempo:
    """Soma o tempo em que cada IA ficou em primeiro plano (sem contar ociosidade > 5 min)."""

    PASSO = 5
    OCIOSO_MAX = 300

    def __init__(self, arquivo: Path | None = None,
                 sonda: Callable[[], tuple[str, str]] | None = None,
                 ocioso: Callable[[], float] | None = None) -> None:
        self.arquivo = arquivo or (app_dir() / "tempo_uso.json")
        self.sonda = sonda or _janela_ativa
        self.ocioso = ocioso or _segundos_ocioso
        self.dados: dict[str, dict[str, float]] = {}
        self.filtro: Callable[[str], bool] | None = None   # app -> conta ou não
        self.lock = threading.Lock()
        self.ativo = threading.Event()
        self._parar = threading.Event()
        self._ultimo_salvo = time.time()
        if self.arquivo.exists():
            try:
                self.dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                self.dados = {}

    def registrar(self, segundos: float) -> str | None:
        try:
            if self.ocioso() > self.OCIOSO_MAX:
                return None
            proc, tit = self.sonda()
        except Exception:  # noqa: BLE001
            return None
        app = classificar_janela(proc, tit)
        if app and self.filtro and not self.filtro(app):
            return None
        if app:
            dia = datetime.now().strftime("%Y-%m-%d")
            with self.lock:
                d = self.dados.setdefault(dia, {})
                d[app] = d.get(app, 0.0) + segundos
        return app

    def salvar(self) -> None:
        with self.lock:
            corte = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
            self.dados = {k: v for k, v in self.dados.items() if k >= corte}
            txt = json.dumps(self.dados, indent=1)
        _escrever_atomico(self.arquivo, txt)

    def resumo(self) -> dict[str, tuple[float, float]]:
        """{app: (segundos_hoje, segundos_7_dias)}"""
        hoje = datetime.now().date()
        out: dict[str, list[float]] = {}
        with self.lock:
            for dia, apps in self.dados.items():
                try:
                    dd = datetime.strptime(dia, "%Y-%m-%d").date()
                except ValueError:
                    continue
                diff = (hoje - dd).days
                for app, seg in apps.items():
                    v = out.setdefault(app, [0.0, 0.0])
                    if diff == 0:
                        v[0] += seg
                    if 0 <= diff < 7:
                        v[1] += seg
        return {k: (v[0], v[1]) for k, v in out.items()}

    def _loop(self) -> None:
        while not self._parar.wait(self.PASSO):
            if self.ativo.is_set():
                self.registrar(self.PASSO)
            if time.time() - self._ultimo_salvo > 60:
                try:
                    self.salvar()
                except Exception:  # noqa: BLE001
                    log.exception("Falha ao salvar tempo")
                self._ultimo_salvo = time.time()

    def iniciar(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="tempo").start()

    def parar(self) -> None:
        self._parar.set()
        try:
            self.salvar()
        except Exception:  # noqa: BLE001
            pass


def formatar_tempo(seg: float) -> str:
    m = int(seg // 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}min" if h else f"{m} min"


# ----------------------------------------------------------------------------
# Iniciar com o Windows (atalho .vbs na pasta Inicializar)
# ----------------------------------------------------------------------------

def _pasta_startup() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def definir_inicio_automatico(ativar: bool, script: Path) -> None:
    if not IS_WINDOWS:
        return
    alvo = _pasta_startup() / "MonitorIA.vbs"
    if not ativar:
        alvo.unlink(missing_ok=True)
        return
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.exists() else Path(sys.executable)
    vbs = (f'Set s = CreateObject("WScript.Shell")\r\n'
           f's.CurrentDirectory = "{script.parent}"\r\n'
           f's.Run """{exe}"" ""{script}""", 0, False\r\n')
    alvo.write_text(vbs, encoding="utf-8")


# ----------------------------------------------------------------------------
# Diagnóstico
# ----------------------------------------------------------------------------

CHAVES_SENSIVEIS = (
    "email", "token", "key", "secret", "cookie", "authorization",
    "account_id", "accountid", "user_id", "userid", "username",
    "full_name", "fullname", "given_name", "family_name",
)


def salvar_diagnostico(servicos: list[Servico]) -> Path:
    def limpar(o: Any) -> Any:
        if isinstance(o, dict):
            return {k: ("***" if any(x in str(k).lower() for x in CHAVES_SENSIVEIS) else limpar(v))
                    for k, v in o.items()}
        if isinstance(o, list):
            return [limpar(v) for v in o]
        return o

    out = {
        "versao": APP_VERSAO,
        "gerado": agora().isoformat(),
        "servicos": [{"nome": s.nome, "erro": s.erro, "info": s.info, "bruto": limpar(s.bruto)} for s in servicos],
    }
    p = app_dir() / "diagnostico.json"
    _escrever_atomico(p, json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return p
