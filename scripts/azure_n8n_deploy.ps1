# Lleva n8n a Azure Container Apps para no depender del PC ni de ngrok.
#
# - n8n corre como Container App `communitylab-n8n` en el entorno `communitylab-env` (1 replica fija).
# - Sus datos (workflows, credenciales, ejecuciones) van a una base `n8n` en el PostgreSQL existente,
#   no a un volumen: SQLite sobre Azure Files falla por bloqueos de archivo.
# - La clave de cifrado de n8n se guarda en Key Vault (`communitylab-n8n-encryption-key`).
# - Al terminar apunta los secretos del Vault a la URL nueva (omitir con -NoActualizarVault).
#
# Coste aproximado: ~1 vCPU / 2 GiB siempre encendido, unos 35-45 USD/mes (ver README).
# Uso:  .\scripts\azure_n8n_deploy.ps1 -VersionN8n 1.x.y     (usa la misma version que tu Docker local)
param(
    [Parameter(Mandatory = $true)][string]$VersionN8n,
    [string]$Grupo = "foundry-fabian",
    [string]$Entorno = "communitylab-env",
    [string]$Vault = "foundry-vault1",
    [string]$Postgres = "communitylab-pg-fabian",
    [string]$BaseN8n = "n8n",
    [string]$App = "communitylab-n8n",
    [string]$ClaveCifrado = "",       # Si migras credenciales de tu n8n local, pasa aqui su N8N_ENCRYPTION_KEY
    [switch]$NoActualizarVault
)
$ErrorActionPreference = "Stop"
function Az-Ok { if ($LASTEXITCODE -ne 0) { throw "Fallo el comando az (codigo $LASTEXITCODE)" } }

Write-Host "==> 1/5 Base de datos '$BaseN8n' en $Postgres"
$estado = az postgres flexible-server show -g $Grupo -n $Postgres --query state -o tsv; Az-Ok
if ($estado -ne "Ready") { throw "PostgreSQL esta en estado '$Estado'. Ejecuta .\scripts\azure_pausar.ps1 -Accion reanudar" }
$bases = az postgres flexible-server db list -g $Grupo --server-name $Postgres --query "[].name" -o tsv; Az-Ok
if ($bases -notcontains $BaseN8n) {
    az postgres flexible-server db create -g $Grupo --server-name $Postgres --name $BaseN8n -o none; Az-Ok
}
$host_pg = az postgres flexible-server show -g $Grupo -n $Postgres --query fullyQualifiedDomainName -o tsv; Az-Ok
$usuario = az keyvault secret show --vault-name $Vault --name communitylab-db-user --query value -o tsv; Az-Ok
$clave_pg = az keyvault secret show --vault-name $Vault --name communitylab-db-password --query value -o tsv; Az-Ok

Write-Host "==> 2/5 Clave de cifrado de n8n en Key Vault"
$ErrorActionPreference = "Continue"   # el secreto puede no existir todavia
$existente = az keyvault secret show --vault-name $Vault --name communitylab-n8n-encryption-key --query value -o tsv 2>$null
$ErrorActionPreference = "Stop"
if ($ClaveCifrado) { $cifrado = $ClaveCifrado }
elseif ($existente) { $cifrado = $existente }
else { $cifrado = -join ((48..57) + (97..102) | Get-Random -Count 48 | ForEach-Object { [char]$_ }) }
if ($cifrado -ne $existente) {
    az keyvault secret set --vault-name $Vault --name communitylab-n8n-encryption-key --value $cifrado -o none; Az-Ok
}

Write-Host "==> 3/5 Container App $App (n8n $VersionN8n)"
$envVars = @(
    "DB_TYPE=postgresdb", "DB_POSTGRESDB_HOST=$host_pg", "DB_POSTGRESDB_PORT=5432",
    "DB_POSTGRESDB_DATABASE=$BaseN8n", "DB_POSTGRESDB_USER=$usuario",
    "DB_POSTGRESDB_PASSWORD=secretref:pg-clave", "DB_POSTGRESDB_SSL_ENABLED=true",
    "DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED=false",
    "N8N_ENCRYPTION_KEY=secretref:cifrado", "N8N_PORT=5678", "N8N_PROTOCOL=https",
    "N8N_PROXY_HOPS=1", "GENERIC_TIMEZONE=America/El_Salvador", "TZ=America/El_Salvador",
    "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=false", "N8N_RUNNERS_ENABLED=true"
)
$ErrorActionPreference = "Continue"   # la app puede no existir todavia
$existe = az containerapp show -g $Grupo -n $App --query name -o tsv 2>$null
$ErrorActionPreference = "Stop"
if (-not $existe) {
    az containerapp create -g $Grupo -n $App --environment $Entorno `
        --image "docker.io/n8nio/n8n:$VersionN8n" --target-port 5678 --ingress external `
        --cpu 1.0 --memory 2.0Gi --min-replicas 1 --max-replicas 1 `
        --secrets "pg-clave=$clave_pg" "cifrado=$cifrado" `
        --env-vars $envVars -o none; Az-Ok
} else {
    az containerapp secret set -g $Grupo -n $App --secrets "pg-clave=$clave_pg" "cifrado=$cifrado" -o none; Az-Ok
    az containerapp update -g $Grupo -n $App --image "docker.io/n8nio/n8n:$VersionN8n" `
        --min-replicas 1 --max-replicas 1 --set-env-vars $envVars -o none; Az-Ok
}

Write-Host "==> 4/5 URL publica y WEBHOOK_URL"
$fqdn = az containerapp show -g $Grupo -n $App --query properties.configuration.ingress.fqdn -o tsv; Az-Ok
$urlN8n = "https://$fqdn/"
az containerapp update -g $Grupo -n $App --set-env-vars "WEBHOOK_URL=$urlN8n" "N8N_EDITOR_BASE_URL=$urlN8n" "N8N_HOST=$fqdn" -o none; Az-Ok
Write-Host "   n8n: $urlN8n"

Write-Host "==> 5/5 Secretos del Vault"
if ($NoActualizarVault) {
    Write-Host "   Omitido (-NoActualizarVault). Cuando importes los workflows, apunta estos secretos a la URL nueva:"
} else {
    az keyvault secret set --vault-name $Vault --name communitylab-n8n-ingest-webhook `
        --value "${urlN8n}webhook/linkedin-events" -o none; Az-Ok
    az keyvault secret set --vault-name $Vault --name communitylab-n8n-approval-webhook `
        --value "${urlN8n}webhook/communitylab-aprobacion" -o none; Az-Ok
    Write-Host "   Actualizados (el panel los lee con cache de ~5 min):"
}
Write-Host "   communitylab-n8n-ingest-webhook   -> ${urlN8n}webhook/linkedin-events"
Write-Host "   communitylab-n8n-approval-webhook -> ${urlN8n}webhook/communitylab-aprobacion"

Write-Host ""
Write-Host "Pasos manuales pendientes (n8n arranca vacio):"
Write-Host "  1. Abre $urlN8n y crea la cuenta de propietario."
Write-Host "  2. Credencial Header Auth 'CommunityLab Webhook Secret' (cabecera X-Webhook-Secret = secreto communitylab-webhook-secret)."
Write-Host "  2b. Credencial Header Auth 'CommunityLab n8n Entrada' (cabecera X-Webhook-Secret = secreto communitylab-n8n-callback-secret): protege los dos Webhook de n8n; el panel y el callback ya envian ese valor."
Write-Host "  3. Importa docs/n8n_workflow_communitylab.json y docs/n8n_workflow_aprobacion.json, asigna las credenciales (Webhook = 'n8n Entrada', nodo HTTP = 'Webhook Secret') y activa ambos."
Write-Host "  4. Crea una API key nueva y guardala con .\scripts\n8n_rotar_api_key.ps1 (cambiando -UrlN8n a la URL nueva)."
Write-Host "  5. Prueba: python scripts\n8n_probar_callback.py --url ${urlN8n}webhook/communitylab-aprobacion"
