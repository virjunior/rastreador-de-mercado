@echo off
REM Abre o bot professor. Deixe esta janela aberta, ao lado da do rastreador:
REM e ela que escuta os botoes do quiz. Ctrl+C ou fechar a janela encerra.
REM
REM Nao abra duas destas ao mesmo tempo: o Telegram entrega cada clique para
REM um escutador so, e metade das respostas sumiria.

chcp 65001 >nul
cd /d "%~dp0"
title Professor

if not exist ".venv\Scripts\python.exe" (
    echo O ambiente .venv nao foi encontrado nesta pasta.
    echo Rode primeiro:  python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

.venv\Scripts\python.exe scripts\professor.py %*

echo.
echo Pressione uma tecla para fechar esta janela.
pause >nul
