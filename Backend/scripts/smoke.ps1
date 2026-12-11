# Smoke HTTP contre l'API DE TEST (port 8090, base `casse_pos_test`).
# Détecte un GRANT manquant : la base et l'API tournent avec le rôle `casse_app`.
#
# Usage :
#   pwsh scripts/smoke.ps1
#   $env:SMOKE_API_URL = "http://127.0.0.1:8091"; pwsh scripts/smoke.ps1

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not $env:SMOKE_API_URL) { $env:SMOKE_API_URL = "http://127.0.0.1:8090" }
$health = "$($env:SMOKE_API_URL.TrimEnd('/'))/health"

Write-Host "==> Démarrage de l'API de test (api-test)"
docker compose -f docker-compose.yml --profile test up -d api-test
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> Attente de $health"
$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    try {
        Invoke-WebRequest -Uri $health -UseBasicParsing -TimeoutSec 3 | Out-Null
        $ready = $true
        break
    } catch {
        Start-Sleep -Seconds 2
    }
}
if (-not $ready) {
    Write-Error "L'API de test ne répond pas sur $health"
    exit 1
}

Write-Host "==> Smoke casse_app"
python scripts/smoke_app_role.py
exit $LASTEXITCODE
