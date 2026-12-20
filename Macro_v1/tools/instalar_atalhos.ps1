# Cria os atalhos do Macro Mouse na Area de Trabalho real do usuario e no Menu Iniciar.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File tools\instalar_atalhos.ps1
param(
    [string]$ExePath = "C:\MacroMouse\MacroMouse.exe",
    [switch]$NoPresetsShortcut,
    [switch]$NoStartMenu
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $ExePath)) {
    Write-Error "Executavel nao encontrado: $ExePath"
    exit 1
}

$exeFull = (Resolve-Path -LiteralPath $ExePath).Path
$exeDir = Split-Path -Parent $exeFull
$desktop = [Environment]::GetFolderPath('Desktop')
$presetsDir = Join-Path $env:APPDATA 'MacroMouse\presets'
New-Item -ItemType Directory -Force -Path $presetsDir | Out-Null

$shell = New-Object -ComObject WScript.Shell

function New-Shortcut {
    param(
        [string]$LnkPath,
        [string]$Target,
        [string]$WorkDir,
        [string]$Icon,
        [string]$Description
    )
    $sc = $shell.CreateShortcut($LnkPath)
    $sc.TargetPath = $Target
    $sc.WorkingDirectory = $WorkDir
    $sc.IconLocation = $Icon
    $sc.Description = $Description
    $sc.Save()
    Write-Host "Atalho criado: $LnkPath"
}

# Atalho principal do programa
New-Shortcut `
    -LnkPath (Join-Path $desktop 'Macro Mouse.lnk') `
    -Target $exeFull `
    -WorkDir $exeDir `
    -Icon "$exeFull,0" `
    -Description 'Gravador e reprodutor de macros'

# Atalho para a pasta de presets em %APPDATA%
if (-not $NoPresetsShortcut) {
    New-Shortcut `
        -LnkPath (Join-Path $desktop 'Presets do Macro Mouse.lnk') `
        -Target $presetsDir `
        -WorkDir $presetsDir `
        -Icon "$exeFull,0" `
        -Description 'Abrir a pasta de presets do Macro Mouse'
}

# Atalho no Menu Iniciar
if (-not $NoStartMenu) {
    $startPrograms = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
    if (Test-Path -LiteralPath $startPrograms) {
        New-Shortcut `
            -LnkPath (Join-Path $startPrograms 'Macro Mouse.lnk') `
            -Target $exeFull `
            -WorkDir $exeDir `
            -Icon "$exeFull,0" `
            -Description 'Gravador e reprodutor de macros'
    }
}
