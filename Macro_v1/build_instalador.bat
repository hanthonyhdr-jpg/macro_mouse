@echo off
setlocal
chcp 65001 >nul
title Build Instalador Macro Mouse
cd /d "%~dp0"

if not exist "build\dist\MacroMouse.exe" (
    echo Executavel nao encontrado. Gerando com PyInstaller...
    where python >nul 2>&1
    if errorlevel 1 (
        echo [ERRO] Python nao encontrado no PATH.
        pause
        exit /b 1
    )
    python -c "import PyInstaller" >nul 2>&1
    if errorlevel 1 (
        echo Instalando PyInstaller...
        python -m pip install -r requirements-build.txt
        if errorlevel 1 goto :fail
    )
    python -m PyInstaller --noconfirm --clean --distpath "build\dist" --workpath "build\work" macro_mouse.spec
    if errorlevel 1 goto :fail
)

set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=C:\Program Files\Inno Setup 7\ISCC.exe"
if not exist "%ISCC%" (
    echo [ERRO] Inno Setup nao encontrado.
    echo Instale o Inno Setup 6 ou 7 para gerar o instalador.
    pause
    exit /b 1
)

echo Compilando instalador com Inno Setup...
"%ISCC%" installer.iss
if errorlevel 1 goto :fail

echo.
echo [OK] Instalador gerado em EXE\MacroMouse_Setup_1.0.0.exe
exit /b 0

:fail
echo.
echo [ERRO] Falha ao gerar o instalador.
pause
exit /b 1
