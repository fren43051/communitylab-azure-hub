# Pausa o reanuda los servicios de CommunityLab que generan coste continuo.
#
# Uso:  .\scripts\azure_pausar.ps1 -Accion pausar      # antes de dormir
#       .\scripts\azure_pausar.ps1 -Accion reanudar    # al volver a trabajar
#       .\scripts\azure_pausar.ps1 -Accion estado      # solo consultar
param(
    [Parameter(Mandatory = $true)][ValidateSet("pausar", "reanudar", "estado")][string]$Accion,
    [string]$Grupo = "foundry-fabian",
    [string]$Postgres = "communitylab-pg-fabian",
    [string[]]$Apps = @("communitylab-api", "communitylab-panel")
)
$ErrorActionPreference = "Continue"
function Az-Ok { if ($LASTEXITCODE -ne 0) { throw "Fallo el comando az (codigo $LASTEXITCODE)" } }

switch ($Accion) {
    "pausar" {
        foreach ($n in $Apps) {
            Write-Host "==> Escalando $n a 0 replicas"
            az containerapp update -g $Grupo -n $n --min-replicas 0 -o none; Az-Ok
        }
        Write-Host "==> Deteniendo PostgreSQL $Postgres (Azure lo reinicia solo a los 7 dias)"
        az postgres flexible-server stop -g $Grupo -n $Postgres -o none; Az-Ok
        Write-Host "Listo. Siguen cobrando (poco): disco de PostgreSQL, Container Registry, Storage, Key Vault, AI Search."
    }
    "reanudar" {
        Write-Host "==> Iniciando PostgreSQL $Postgres"
        az postgres flexible-server start -g $Grupo -n $Postgres -o none; Az-Ok
        foreach ($n in $Apps) {
            Write-Host "==> Dejando $n con 1 replica minima"
            az containerapp update -g $Grupo -n $n --min-replicas 1 -o none; Az-Ok
        }
        Write-Host "Listo. Los servicios vuelven a estar activos."
    }
    "estado" {
        az postgres flexible-server show -g $Grupo -n $Postgres --query "{postgres:name,estado:state}" -o table
        az containerapp list -g $Grupo --query "[].{app:name,minReplicas:properties.template.scale.minReplicas,estado:properties.runningStatus}" -o table
    }
}
