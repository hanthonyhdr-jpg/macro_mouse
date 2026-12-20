@echo off
chcp 65001 >nul
title Macro Mouse

cd /d "%~dp0"

python -c "import pynput, tkinter" >nul 2>&1
if errorlevel 1 (
    echo Dependencias ausentes. Executando instalar.bat...
    call "%~dp0instalar.bat"
)

python macro_mouse.py
if errorlevel 1 (
    echo.
    echo [ERRO] A aplicacao encerrou com erro.
    pause
)
