<div align="center">

<img src="recursos/logo_256.png" alt="AI Time Tracker Logo" width="140" />

# AI Time Tracker

**Painel leve na bandeja do Windows para monitorar limites de cota e tempo ativo nas principais IAs.**

*by **OrdepRoinuj** · powered by **Gemi & Gravi***

[![Plataforma](https://img.shields.io/badge/Windows-10%20%7C%2011-26262c?style=for-the-badge&logo=windows11&logoColor=ececf1)](#pré-requisitos)
[![Python](https://img.shields.io/badge/Python-3.10%2B-4caf50?style=for-the-badge&logo=python&logoColor=white)](#pré-requisitos)
[![Extensão](https://img.shields.io/badge/Chrome%20%7C%20Edge-Manifest%20V3-e05252?style=for-the-badge&logo=googlechrome&logoColor=white)](#extensão-do-navegador-gemini-e-chatgpt)
[![Privacidade](https://img.shields.io/badge/100%25%20Local-DPAPI-e0b341?style=for-the-badge&logo=shield&logoColor=1b1b1f)](#privacidade-e-aviso-importante)

[Recursos](#recursos) · [Instalação](#instalação-e-execução) · [Configuração](#configuração-por-serviço) · [Diagnóstico](#diagnóstico-e-solução-de-problemas)

</div>

---



# AI Time Tracker (MonitorIA)

> *by OrdepRoinuj · powered by Gemi & Gravi*

Aplicativo leve para a bandeja do Windows (próximo ao relógio) que reúne em um único painel os limites de uso e o tempo ativo nas principais plataformas de IA.

## Recursos

- **Claude (app / web / Claude Code):** acompanha as janelas de 5 horas e semanal via cookie `sessionKey` (criptografado localmente com DPAPI do Windows) ou automaticamente pelo login do **Claude Code**.
- **Antigravity IDE:** detecta o servidor local (`127.0.0.1`) via `psutil` e exibe a cota de cada grupo de modelos (janelas de 5h e semanal).
- **Gemini (app / web):** lê os limites de 5 horas e semanal por meio da extensão incluída para Chrome/Edge.
- **ChatGPT / Codex:** lê os limites do plano (5h, semanal ou mensal) automaticamente pelo login do **Codex** (`~/.codex/auth.json`) ou pela extensão do navegador como alternativa.
- **Tempo de uso (janela ativa):** contabiliza os minutos em Claude, ChatGPT, Gemini e Antigravity hoje e nos últimos 7 dias — apenas com a janela em primeiro plano e sem ociosidade acima de 5 minutos.
- **Recomendação inteligente:** indica onde há mais cota livre para usar Claude e Gemini agora e quando o ChatGPT/Codex será liberado.
- **Notificações e ícone dinâmico:** anel na bandeja indica a disponibilidade de Claude (verde > 50%, amarelo até 50%, vermelho até 20%) e envia avisos configuráveis quando um limite está acabando ou é liberado.

---

## Pré-requisitos

- **Windows 10/11**
- **Python 3.10 ou superior** ([python.org/downloads](https://www.python.org/downloads/)) — marque **"Add python.exe to PATH"** durante a instalação.
- **Google Chrome** ou **Microsoft Edge** (para leitura de Gemini e, opcionalmente, ChatGPT).

---

## Instalação e Execução

1. Clone ou baixe este repositório em uma pasta fixa (ex.: `C:\Users\SeuNome\MonitorIA`):
   ```powershell
   git clone [https://github.com/SEU_USUARIO/SEU_REPOSITORIO.git](https://github.com/SEU_USUARIO/SEU_REPOSITORIO.git)
   cd SEU_REPOSITORIO

   ---

<div align="center">

<img src="recursos/icone_32.png" alt="Ícone AI Time Tracker" width="24" />

**AI Time Tracker (MonitorIA)** · desenvolvido por **OrdepRoinuj** *(ORD Modding)*
<sub>powered by Gemi & Gravi · 100% local no seu PC</sub>

</div>
