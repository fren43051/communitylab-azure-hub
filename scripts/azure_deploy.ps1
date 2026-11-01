# Despliega CommunityLab en Azure Container Apps (idempotente: se puede re-ejecutar para actualizar).
#
# Requisitos: `az login` hecho y los recursos base creados en el grupo (ver README, seccion Despliegue):
#   ACR (communitylabfabianacr), Container Apps Environment (communitylab-env),
#   Key Vault (foundry-vault1), Storage (communitylabfabian), PostgreSQL (communitylab-pg-fabian).
#
# Uso:  .\scripts\azure_deploy.ps1
#
# El login del panel lee usuario y clave de Key Vault (secretos communitylab-panel-user y
# communitylab-panel-password); sin ellos el panel NO se abre.
#
# LLM y trazado: por defecto usa Nebius (secreto communitylab-nebius-api-key) y LangSmith (communitylab-langsmith-api-key).
# Con -LangSmithTracing false se apaga el trazado (el contenido de los mensajes se envia a LangSmith si esta activo);
# con -ProveedorLlm azure-claude se vuelve al modelo anterior.
param(
    [string]$Grupo = "foundry-fabian",
    [string]$Acr = "communitylabfabianacr",
    [string]$Entorno = "communitylab-env",
    [string]$Vault = "foundry-vault1",
    [string]$Storage = "communitylabfabian",
    [string]$Foundry = "foundry-fabian",
    [string]$ProyectoFoundry = "proj-default",
    [string]$Busqueda = "proj-default-srch-32y7",
    [string]$Imagen = "communitylab",
    [string]$ProveedorLlm = "nebius",
    [string]$LangSmithTracing = "true",
    [string]$LangSmithProyecto = "communitylab-azure-hub",
    [string]$Etiqueta = (Get-Date -Format "yyyyMMddHHmmss")
)
# Los avisos de az (stderr) no deben abortar; se valida el codigo de salida con Az-Ok.
$ErrorActionPreference = "Continue"
# Evita errores de codificacion (cp1252) al mostrar los logs de `az acr build` en Windows.
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)

function Az-Ok { if ($LASTEXITCODE -ne 0) { throw "Fallo el comando az (codigo $LASTEXITCODE)" } }

$loginServer = az acr show -n $Acr --query loginServer -o tsv; Az-Ok
$imagenCompleta = "$loginServer/${Imagen}:$Etiqueta"

Write-Host "==> 1/4 Construyendo imagen en ACR: $imagenCompleta"
# --no-logs: evita el fallo de codificacion de la CLI en Windows; se consulta el estado hasta que termine.
az acr build -r $Acr -t "${Imagen}:$Etiqueta" -t "${Imagen}:latest" --no-logs . ; Az-Ok
$estado = ""
for ($i = 0; $i -lt 120; $i++) {
    Start-Sleep -Seconds 5
    $estado = az acr task list-runs -r $Acr --top 1 --query "[0].status" -o tsv; Az-Ok
    Write-Host "   estado de la construccion: $estado"
    if ($estado -in @("Succeeded", "Failed", "Error", "Canceled", "Timeout")) { break }
}
if ($estado -ne "Succeeded") { throw "La construccion de la imagen termino con estado '$estado'. Revisa: az acr task logs -r $Acr" }

$vaultId = az keyvault show -n $Vault --query id -o tsv; Az-Ok
$storageId = az storage account show -n $Storage -g $Grupo --query id -o tsv; Az-Ok
$acrId = az acr show -n $Acr --query id -o tsv; Az-Ok
$foundryId = az cognitiveservices account show -n $Foundry -g $Grupo --query id -o tsv; Az-Ok
$proyectoId = "$foundryId/projects/$ProyectoFoundry"
$busquedaId = az resource show -g $Grupo -n $Busqueda --resource-type Microsoft.Search/searchServices --query id -o tsv; Az-Ok

$dominio = az containerapp env show -g $Grupo -n $Entorno --query properties.defaultDomain -o tsv; Az-Ok

$envComun = @(
    "PANEL_URL=https://communitylab-panel.$dominio",
    "SECRETS_BACKEND=azure-keyvault",
    "AZURE_KEYVAULT_NAME=$Vault",
    "AZURE_KEYVAULT_URL=https://$Vault.vault.azure.net/",
    "AZURE_STORAGE_ACCOUNT=$Storage",
    "AZURE_STORAGE_CONTAINER=activos-marketing",
    "LLM_PROVIDER=$ProveedorLlm",
    "LANGSMITH_TRACING=$LangSmithTracing",
    "LANGSMITH_PROJECT=$LangSmithProyecto",
    "AZURE_CLAUDE_DEPLOYMENT=claude-sonnet-5",
    "AZURE_OPENAI_DEPLOYMENT=gpt-5-mini",
    "AZURE_OPENAI_API_VERSION=2024-08-01-preview",
    "WEBHOOK_MAX_ITEMS=100"
)

# nombre, puerto, comando de arranque (vacio = el CMD de la imagen) y variables extra.
# Streamlit se configura por variables STREAMLIT_* (la CLI de az confunde los parametros --server.*).
# El panel va con UNA sola replica: su sesion (login, lote cargado) vive en memoria del proceso y el bloqueo por
# intentos fallidos tambien; con varias replicas sin afinidad de sesion el usuario perderia el estado al azar.
$apps = @(
    @{ Nombre = "communitylab-api";   Puerto = 8000; MaxReplicas = 2; Comando = @(); Extra = @() },
    @{ Nombre = "communitylab-panel"; Puerto = 8501; MaxReplicas = 1; Comando = @("streamlit", "run", "app/streamlit_app.py"); Extra = @(
        "STREAMLIT_SERVER_PORT=8501", "STREAMLIT_SERVER_ADDRESS=0.0.0.0", "STREAMLIT_SERVER_HEADLESS=true",
        "STREAMLIT_BROWSER_GATHER_USAGE_STATS=false") }
)

foreach ($app in $apps) {
    $n = $app.Nombre
    Write-Host "==> 2/4 Contenedor: $n"
    $existe = az containerapp list -g $Grupo --query "[?name=='$n'].name" -o tsv; Az-Ok
    if (-not $existe) {
        $cmd = @("containerapp", "create", "-g", $Grupo, "-n", $n, "--environment", $Entorno,
            "--image", $imagenCompleta, "--target-port", $app.Puerto, "--ingress", "external",
            "--registry-server", $loginServer, "--registry-identity", "system",
            "--system-assigned", "--min-replicas", "1", "--max-replicas", "$($app.MaxReplicas)",
            "--cpu", "0.5", "--memory", "1Gi", "--env-vars") + $envComun + $app.Extra
        if ($app.Comando.Count -gt 0) { $cmd += @("--command") + $app.Comando }
        az @cmd -o none; Az-Ok
    } else {
        $todas = $envComun + $app.Extra
        az containerapp update -g $Grupo -n $n --image $imagenCompleta --max-replicas $app.MaxReplicas --set-env-vars @todas -o none; Az-Ok
    }

    Write-Host "==> 3/4 Permisos (identidad administrada) de $n"
    $principal = az containerapp show -g $Grupo -n $n --query identity.principalId -o tsv; Az-Ok
    # Foundry (agente y memoria), AI Search (base de conocimiento) y OpenAI (embeddings).
    $roles = @(
        @("Key Vault Secrets User", $vaultId), @("Storage Blob Data Contributor", $storageId), @("AcrPull", $acrId),
        @("Foundry User", $proyectoId), @("Search Index Data Contributor", $busquedaId),
        @("Cognitive Services OpenAI User", $foundryId)
    )
    # El rol 'Foundry User' (antes 'Azure AI User') se asigna sobre el proyecto; los fallos se muestran como aviso.
    foreach ($rol in $roles) {
        $salida = az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal `
            --role $rol[0] --scope $rol[1] -o none 2>&1
        if ($LASTEXITCODE -ne 0 -and "$salida" -notmatch "already exists") {
            Write-Warning "No se pudo asignar el rol '$($rol[0])' a $n : $salida"
        }
    }
}

Write-Host "==> 4/4 URLs publicas"
foreach ($app in $apps) {
    $fqdn = az containerapp show -g $Grupo -n $app.Nombre --query properties.configuration.ingress.fqdn -o tsv
    Write-Host ("  {0}: https://{1}" -f $app.Nombre, $fqdn)
}
