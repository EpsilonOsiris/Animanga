# Lanzador para Windows (PowerShell 5.1 o 7). Crea un venv la primera vez y abre la UI.
# Uso: powershell -ExecutionPolicy Bypass -File run.ps1 [--fake]
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$py = $env:PYTHON
if (-not $py) { $py = "python" }

if (-not (Test-Path ".venv")) {
    Write-Host "Creando entorno virtual en .venv ..."
    & $py -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "No se pudo crear el venv" }
    & .\.venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
    & .\.venv\Scripts\python.exe -m pip install -e .
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron instalar las dependencias" }
}

if (-not (Test-Path "config.yaml")) {
    Copy-Item "config.example.yaml" "config.yaml"
    Write-Host "Se creo config.yaml a partir de config.example.yaml; ajustalo a tu maquina."
}

& .\.venv\Scripts\python.exe -m animanga serve @args
