@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Monitor de IA

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo.
  echo  Python nao encontrado.
  echo  Instale em https://www.python.org/downloads/  ^(marque "Add python.exe to PATH"^)
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\pythonw.exe" (
  echo Preparando o ambiente pela primeira vez, aguarde...
  %PY% -m venv .venv || goto erro
  ".venv\Scripts\python.exe" -m pip install --upgrade pip -q
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt -q || goto erro
)

start "" ".venv\Scripts\pythonw.exe" "%~dp0monitor_ia.py"
exit /b 0

:erro
echo.
echo  Algo deu errado na instalacao. Veja a mensagem acima.
pause
exit /b 1
