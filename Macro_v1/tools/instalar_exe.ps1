# Implanta o EXE (arquivo unico) do Macro Mouse em C:\MacroMouse, migra os presets
# para %APPDATA% e cria os atalhos na Area de Trabalho/Menu Iniciar.
param(
    [string]$SourceExe = (Join-Path $PSScriptRoot '..\build\dist\MacroMouse.exe'),
    [string]$InstallDir = 'C:\MacroMouse',
    [switch]$NoShortcuts
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $SourceExe)) {
    Write-Error "Executavel nao encontrado: $SourceExe"
    exit 1
}
$srcExe = (Resolve-Path -LiteralPath $SourceExe).Path
$exeName = 'MacroMouse.exe'

# Encerra instancia antiga, se estiver aberta, para permitir substituir o arquivo.
$running = Get-Process -Name 'MacroMouse' -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "Encerrando instancia em execucao do Macro Mouse..."
    $running | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 600
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

# Remove pasta _internal de builds antigos (formato onedir); o EXE atual e arquivo unico.
$internalDir = Join-Path $InstallDir '_internal'
if (Test-Path -LiteralPath $internalDir) {
    Remove-Item -LiteralPath $internalDir -Recurse -Force
}

$destExe = Join-Path $InstallDir $exeName
Copy-Item -LiteralPath $srcExe -Destination $destExe -Force
Write-Host "Executavel copiado para: $destExe"

# Presets atuais do projeto -> %APPDATA%\MacroMouse\presets (sem sobrescrever existentes)
$presetsDest = Join-Path $env:APPDATA 'MacroMouse\presets'
New-Item -ItemType Directory -Force -Path $presetsDest | Out-Null
$repoPresets = Join-Path $PSScriptRoot '..\presets'
if (Test-Path -LiteralPath $repoPresets) {
    Get-ChildItem -LiteralPath $repoPresets -Filter '*.json' -File | ForEach-Object {
        $dest = Join-Path $presetsDest $_.Name
        if (-not (Test-Path -LiteralPath $dest)) {
            Copy-Item -LiteralPath $_.FullName -Destination $dest
            Write-Host "Preset migrado: $($_.Name)"
        }
    }
}
Write-Host "Presets em: $presetsDest"

# Copia os planos para a pasta de instalacao (se existirem)
$planSrc = Join-Path $PSScriptRoot '..\EXE\PLANO.md'
if (Test-Path -LiteralPath $planSrc) {
    Copy-Item -LiteralPath $planSrc -Destination (Join-Path $InstallDir 'PLANO.md') -Force
}
$fixPlanSrc = Join-Path $PSScriptRoot '..\EXE\PLANO_CORRECOES.md'
if (Test-Path -LiteralPath $fixPlanSrc) {
    Copy-Item -LiteralPath $fixPlanSrc -Destination (Join-Path $InstallDir 'PLANO_CORRECOES.md') -Force
}

# Cria uma copia portatil do EXE na pasta EXE do projeto (facil de copiar para outro PC)
$portableDir = Join-Path $PSScriptRoot '..\EXE'
if (Test-Path -LiteralPath $portableDir) {
    Copy-Item -LiteralPath $srcExe -Destination (Join-Path $portableDir $exeName) -Force
    Write-Host "Copia portatil: $(Join-Path $portableDir $exeName)"
}

if (-not $NoShortcuts) {
    & (Join-Path $PSScriptRoot 'instalar_atalhos.ps1') -ExePath $destExe
    if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}
