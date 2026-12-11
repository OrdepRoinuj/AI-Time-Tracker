<div align="center">

<img src="recursos/logo_256.png" alt="AI Time Tracker Logo" width="140" />

# AI Time Tracker

**Lightweight Windows system tray panel for monitoring quota limits and active usage time across major AI platforms.**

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

A lightweight Windows system tray application (located near the clock) that consolidates usage limits and active time across major AI platforms into a single dashboard.

## Features

- **Claude (app / web / Claude Code):** Tracks 5-hour and weekly usage windows via a `sessionKey` cookie (encrypted locally using Windows DPAPI) or automatically through your **Claude Code** login.
- **Antigravity IDE:** Detects the local server (`127.0.0.1`) using `psutil` and displays the quota for each model group (5-hour and weekly windows).
- **Gemini (app / web):** Reads 5-hour and weekly usage limits via the included Chrome/Edge browser extension.
- **ChatGPT / Codex:** Automatically reads plan limits (5-hour, weekly, or monthly) via your **Codex** login (`~/.codex/auth.json`) or, alternatively, through the browser extension.
- **Usage Time (active window):** Tracks the time spent (in minutes) on Claude, ChatGPT, Gemini, and Antigravity—both for today and the last 7 days—counting only when the application is in the foreground and excluding periods of inactivity exceeding 5 minutes.
- **Smart Recommendations:** Suggests where you have the most remaining quota for Claude and Gemini, and indicates when your ChatGPT/Codex access will be reset.
- **Notifications & Dynamic Icon:** A ring around the tray icon indicates Claude’s availability (green: >50%, yellow: up to 50%, red: up to 20%). The app also sends configurable alerts when a limit is nearing exhaustion or has been reset.

---

## Prerequisites

- **Windows 10/11**
- **Python 3.10 or higher** ([python.org/downloads](https://www.python.org/downloads/)) — ensure you check the **"Add python.exe to PATH"** option during installation. - **Google Chrome** or **Microsoft Edge** (for reading Gemini and, optionally, ChatGPT).

---

## Installation and Execution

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
