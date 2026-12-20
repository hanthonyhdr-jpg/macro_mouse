@echo off
setlocal
chcp 65001 >nul
title Build Macro Mouse EXE
cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado no PATH.
    pause
    exit /b 1
)

python -c "import tkinter, pynput" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias de runtime...
    python -m pip install -r requirements.txt
    if errorlevel 1 goto :fail
)

python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo Instalando PyInstaller...
    python -m pip install -r requirements-build.txt
    if errorlevel 1 goto :fail
)

if not exist "assets\icon.ico" (
    python -c "import PIL" >nul 2>&1
    if errorlevel 1 (
        echo Instalando Pillow para gerar o icone...
        python -m pip install pillow
        if errorlevel 1 goto :fail
    )
    echo Gerando icone...
    python "tools\make_icon.py"
    if errorlevel 1 goto :fail
)

echo Gerando executavel com PyInstaller...
python -m PyInstaller --noconfirm --clean --distpath "build\dist" --workpath "build\work" macro_mouse.spec
if errorlevel 1 goto :fail

echo Instalando em C:\MacroMouse e criando atalhos...
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\instalar_exe.ps1"
if errorlevel 1 goto :fail

echo.
echo [OK] Macro Mouse instalado em C:\MacroMouse\MacroMouse.exe (arquivo unico)
echo      Copia portatil em EXE\MacroMouse.exe
echo      Presets em %APPDATA%\MacroMouse\presets
echo      Atalhos criados na Area de Trabalho.
exit /b 0

:fail
echo.
echo [ERRO] Falha na geracao/instalacao do executavel.
pause
exit /b 1
