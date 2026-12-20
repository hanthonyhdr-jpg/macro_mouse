@echo off
chcp 65001 >nul
title Instalar Requisitos - Macro Mouse

echo Verificando Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado no PATH.
    echo Instale o Python 3.10+ e marque "Add Python to PATH".
    pause
    exit /b 1
)

echo Atualizando pip...
python -m pip install --upgrade pip

echo Instalando dependencias de requirements.txt...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERRO] Falha ao instalar os requisitos.
    pause
    exit /b 1
)

echo.
echo [OK] Requisitos instalados com sucesso!
pause
