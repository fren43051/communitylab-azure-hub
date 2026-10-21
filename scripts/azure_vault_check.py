"""
Verificación de punta a punta de la resolución de secretos y del acceso a Azure.

No imprime ningún valor sensible: solo nombres, longitudes y estados.
Sirve tanto en local (mediante az login) como en Azure Container Apps / VMs (mediante Managed Identity).

Uso:
    python scripts/azure_vault_check.py
    python scripts/azure_vault_check.py --storage   # además comprueba Azure Blob Storage
"""
import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv

load_dotenv()

from src.config.secrets import (
    SECRETS_EN_VAULT, backend_activo, obtener_secreto,
    ttl_cache_segundos, obtener_vault_url,
)

log = print


def comprobar_secretos() -> int:
    fallos = 0

    log("=== Backend de secretos ===")
    log(f"  SECRETS_BACKEND : {backend_activo()}")
    try:
        log(f"  KEYVAULT_URL    : {obtener_vault_url()}")
    except Exception:
        log(f"  KEYVAULT_URL    : <no configurada>")
    log(f"  TTL cache       : {ttl_cache_segundos():.0f}s")
    log("")
    log("=== Resolución de secretos ===")

    for variable, nombre_secreto in SECRETS_EN_VAULT.items():
        try:
            valor = obtener_secreto(variable)
        except Exception as error:
            log(f"  [FALLO] {variable:32} {type(error).__name__}: {error}")
            fallos += 1
            continue

        if valor:
            log(f"  [OK]    {variable:32} -> {nombre_secreto} (len={len(valor)})")
        else:
            log(f"  [OMIT]  {variable:32} -> no configurado (None)")

    return fallos


def comprobar_blob_storage() -> int:
    from src.storage.azure_storage import obtener_blob_service_client

    log("")
    log("=== Azure Blob Storage ===")
    contenedor = os.getenv("AZURE_STORAGE_CONTAINER", "activos-marketing")

    try:
        servicio = obtener_blob_service_client()
        contenedor_client = servicio.get_container_client(contenedor)
        existe = contenedor_client.exists()
        log(f"  [OK] Conexión establecida a Azure Storage. Contenedor '{contenedor}' existe: {existe}")
        return 0
    except Exception as e:
        log(f"  [FALLO] Azure Storage: {e}")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifica secretos y almacenamiento en Azure")
    parser.add_argument("--storage", action="store_true", help="Comprobar además Azure Blob Storage")
    args = parser.parse_args()

    fallos = comprobar_secretos()
    if args.storage:
        fallos += comprobar_blob_storage()

    log("")
    if fallos == 0:
        log("=> Todos los chequeos pasaron con éxito.")
    else:
        log(f"=> Hubo {fallos} fallo(s).")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
