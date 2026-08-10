@echo off
REM Abre o rastreador em modo continuo. Deixe esta janela aberta: ele faz o
REM resto sozinho, uma rodada a cada 15 minutos. Feche a janela ou tecle
REM Ctrl+C para encerrar.

chcp 65001 >nul
cd /d "%~dp0"
title Rastreador de Mercado

if not exist ".venv\Scripts\python.exe" (
    echo O ambiente .venv nao foi encontrado nesta pasta.
    echo Rode primeiro:  python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

.venv\Scripts\python.exe scripts\monitorar.py %*

echo.
echo Pressione uma tecla para fechar esta janela.
pause >nul
