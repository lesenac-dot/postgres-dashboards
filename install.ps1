[CmdletBinding()]
param(
    [string]$Python = "py",
    [string]$PythonVersion = "3.12"
)
$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir

if ($Python -eq "py") {
    & py "-$PythonVersion" -m venv .venv
} else {
    & $Python -m venv .venv
}
if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o ambiente virtual." }

$VenvPython = Join-Path $ProjectDir ".venv\Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $ProjectDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências." }

Write-Host ""
Write-Host "Postgres Dashboards instalado." -ForegroundColor Green
Write-Host "Execute: .\.venv\Scripts\python.exe app.py --help"
