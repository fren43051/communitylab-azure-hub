# Rota la API key de n8n en Key Vault sin pegarla en el chat ni en archivos.
#
# 1. En n8n: Settings > n8n API > Create an API key (scopes de workflows; ver docs) y copia la clave.
# 2. Ejecuta:  .\scripts\n8n_rotar_api_key.ps1
#    La clave se pide oculta, se prueba contra n8n, se guarda como nueva version del secreto
#    `communitylab-n8n-api-key` y se desactivan las versiones anteriores.
# 3. En n8n, elimina la clave antigua.
#
# Uso:  .\scripts\n8n_rotar_api_key.ps1 -UrlN8n https://<tu-n8n>   (o define la variable de entorno N8N_URL)
param(
    [string]$Vault = "foundry-vault1",
    [string]$Secreto = "communitylab-n8n-api-key",
    [string]$UrlN8n = $env:N8N_URL
)
$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($UrlN8n)) { throw "Indica la URL de n8n con -UrlN8n o la variable de entorno N8N_URL." }
$UrlN8n = $UrlN8n.TrimEnd('/')

$segura = Read-Host -AsSecureString "Pega la NUEVA API key de n8n (no se muestra)"
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
try { $clave = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
if ([string]::IsNullOrWhiteSpace($clave)) { throw "La clave esta vacia." }

Write-Host "==> Probando la clave contra $UrlN8n"
$cab = @{ "X-N8N-API-KEY" = $clave; "ngrok-skip-browser-warning" = "1" }
try { $r = Invoke-RestMethod -Uri "$UrlN8n/api/v1/workflows?limit=1" -Headers $cab -TimeoutSec 30 }
catch { throw "n8n rechazo la clave ($($_.Exception.Message)). No se guardo nada." }
Write-Host "   OK: la clave funciona."

# Version vigente antes de cambiar (para desactivar las antiguas despues).
$antiguas = @(az keyvault secret list-versions --vault-name $Vault --name $Secreto --query "[?attributes.enabled].id" -o tsv 2>$null)

Write-Host "==> Guardando nueva version en Key Vault ($Vault/$Secreto)"
$nuevo = az keyvault secret set --vault-name $Vault --name $Secreto --value $clave --query id -o tsv
if ($LASTEXITCODE -ne 0) { throw "No se pudo guardar el secreto." }

foreach ($id in $antiguas) {
    if ($id -and $id -ne $nuevo) {
        Write-Host "==> Desactivando version antigua $($id.Split('/')[-1])"
        az keyvault secret set-attributes --id $id --enabled false -o none
    }
}

$leida = az keyvault secret show --vault-name $Vault --name $Secreto --query value -o tsv
$ok = ($leida -eq $clave)
$clave = $null; $leida = $null
if (-not $ok) { throw "El valor leido del Vault no coincide." }
Write-Host "Listo. Key Vault tiene solo la clave nueva activa. Ahora elimina la antigua en n8n (Settings > n8n API)."
