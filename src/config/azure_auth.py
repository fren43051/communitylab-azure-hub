"""
Autenticación unificada para servicios de Azure.

Provee `obtener_credencial_azure()` utilizando `DefaultAzureCredential`.
Esto permite resolver la identidad de forma transparente en dos contextos:
  1. En desarrollo local: utiliza la sesión activa del Azure CLI (`az login`) o variables de entorno.
  2. En despliegue Azure (Container Apps / App Service / VMs): utiliza Managed Identity nativo sin claves en disco.
"""
import logging
from azure.identity import DefaultAzureCredential

logger = logging.getLogger(__name__)

_credencial_global = None


def obtener_credencial_azure() -> DefaultAzureCredential:
    """Devuelve la credencial predeterminada de Azure (singleton en memoria)."""
    global _credencial_global
    if _credencial_global is None:
        _credencial_global = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    return _credencial_global
