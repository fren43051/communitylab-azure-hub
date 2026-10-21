"""
Cliente Azure Blob Storage para CommunityLab.

Sube el paquete de activos generado como JSON al contenedor de blobs configurado
y verifica la lectura del objeto tras subirlo (`comprobacion_lectura`), confirmando
la persistencia efectiva en Azure Storage.

La autenticación se realiza mediante:
  1. Conexión por cadena `AZURE_STORAGE_CONNECTION_STRING` (resuelta desde Azure Key Vault o .env), o
  2. Identidad gestionada / DefaultAzureCredential vía `obtener_credencial_azure()`.
"""
import json
import logging
import os
from datetime import date
from dotenv import load_dotenv

from src.config.secrets import obtener_secreto

load_dotenv()
logger = logging.getLogger(__name__)


def obtener_blob_service_client():
    """Construye y devuelve un cliente de Azure Blob Storage."""
    from azure.storage.blob import BlobServiceClient
    from src.config.azure_auth import obtener_credencial_azure

    conn_str = obtener_secreto("AZURE_STORAGE_CONNECTION_STRING")
    if conn_str:
        return BlobServiceClient.from_connection_string(conn_str)

    account_name = os.getenv("AZURE_STORAGE_ACCOUNT", "communitylabfabian")
    account_url = f"https://{account_name}.blob.core.windows.net"
    credencial = obtener_credencial_azure()
    return BlobServiceClient(account_url=account_url, credential=credencial)


def subir_paquete_a_storage(paquete_final, periodo_referencia: str, sufijo: str = "borrador") -> dict:
    """
    Sube el paquete de distribución a Azure Blob Storage y relee el blob para confirmar
    que la escritura persistió correctamente (comprobacion_lectura=True solo si tuvo éxito).
    """
    container_name = os.getenv("AZURE_STORAGE_CONTAINER", "activos-marketing")
    sufijo_limpio = "".join(c for c in sufijo if c.isalnum() or c in "-_") or "borrador"
    ruta_objeto = (
        f"activos/{date.today().isoformat()}-{periodo_referencia}/"
        f"paquete-distribucion-{sufijo_limpio}.json"
    )

    try:
        cliente_servicio = obtener_blob_service_client()
        cliente_contenedor = cliente_servicio.get_container_client(container_name)

        if not cliente_contenedor.exists():
            cliente_contenedor.create_container()

        cliente_blob = cliente_contenedor.get_blob_client(ruta_objeto)

        contenido_dict = (
            paquete_final.model_dump(mode="json")
            if hasattr(paquete_final, "model_dump")
            else paquete_final
        )
        contenido = json.dumps(contenido_dict, ensure_ascii=False, indent=2)

        cliente_blob.upload_blob(contenido.encode("utf-8"), overwrite=True)

        comprobacion_lectura = False
        detalle_error = None
        try:
            stream_descarga = cliente_blob.download_blob()
            leido = stream_descarga.readall().decode("utf-8")
            comprobacion_lectura = json.loads(leido) == contenido_dict
        except Exception as error_lectura:
            comprobacion_lectura = False
            detalle_error = str(error_lectura)

        return {
            "contenedor": container_name,
            "ruta_objeto": ruta_objeto,
            "status": "guardado_con_exito" if comprobacion_lectura else "guardado_error",
            "comprobacion_lectura": comprobacion_lectura,
            "detalle_error": detalle_error,
        }

    except Exception as e:
        logger.error(f"Error subiendo a Azure Blob Storage: {e}")
        return {
            "contenedor": container_name,
            "ruta_objeto": ruta_objeto,
            "status": "guardado_error",
            "comprobacion_lectura": False,
            "detalle_error": str(e),
        }


# Alias para compatibilidad
subir_paquete_a_azure = subir_paquete_a_storage
