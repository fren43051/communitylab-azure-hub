"""
Resolución centralizada de secretos del proyecto CommunityLab en Microsoft Azure.

Todo módulo que necesite una credencial debe llamar a `obtener_secreto()` en
lugar de leer `os.getenv()` directamente. Ese único punto de entrada es lo que
permite alternar backends (entorno local o Azure Key Vault) con caché en memoria.

Backends:
    SECRETS_BACKEND=env              -> valores del entorno / archivo .env (desarrollo y pruebas locales)
    SECRETS_BACKEND=azure-keyvault   -> Azure Key Vault con caché en memoria (TTL) y DefaultAzureCredential

Las variables de configuración no sensibles (nombres de contenedor, modelos)
siguen leyéndose del entorno.
"""
import os
import threading
import time

from dotenv import load_dotenv

from src.config.azure_auth import obtener_credencial_azure

load_dotenv()

BACKEND_ENV = "env"
BACKEND_AZURE_KEYVAULT = "azure-keyvault"

_BACKENDS_VALIDOS = (BACKEND_ENV, BACKEND_AZURE_KEYVAULT)

# Mapa variable de entorno -> nombre del secreto en Azure Key Vault.
# En Azure Key Vault los nombres solo permiten caracteres alfanuméricos y guiones [a-zA-Z0-9-].
SECRETS_EN_VAULT = {
    "AZURE_OPENAI_API_KEY": "communitylab-azure-openai-key",
    "AZURE_OPENAI_ENDPOINT": "communitylab-azure-openai-endpoint",
    "AZURE_OPENAI_DEPLOYMENT": "communitylab-azure-openai-deployment",
    "AZURE_STORAGE_CONNECTION_STRING": "communitylab-storage-connection-string",
    "WEBHOOK_SECRET": "communitylab-webhook-secret",
    "PANEL_USER": "communitylab-panel-user",
    "PANEL_PASSWORD": "communitylab-panel-password",
    "ANTHROPIC_API_KEY": "communitylab-anthropic-api-key",
    "OPENAI_API_KEY": "communitylab-openai-api-key",
    "GOOGLE_API_KEY": "communitylab-google-api-key",
    "LANGSMITH_API_KEY": "communitylab-langsmith-api-key",
    "NEBIUS_API_KEY": "communitylab-nebius-api-key",
    "DB_CONNECTION_STRING": "communitylab-db-conn",
    "DB_USER": "communitylab-db-user",
    "DB_PASSWORD": "communitylab-db-password",
    "N8N_APPROVAL_WEBHOOK_URL": "communitylab-n8n-approval-webhook",
    "N8N_CALLBACK_SECRET": "communitylab-n8n-callback-secret",
    "N8N_INGEST_WEBHOOK_URL": "communitylab-n8n-ingest-webhook",
}

DEFAULT_CACHE_TTL_SEGUNDOS = 300.0

_cache: dict[str, tuple[float, str]] = {}
_bloqueo = threading.Lock()
_secret_client_global = None


class SecretoNoDisponibleError(RuntimeError):
    """El secreto exigido no pudo resolverse con el backend activo."""


def backend_activo() -> str:
    """Backend de secretos declarado en el entorno; por defecto 'env'."""
    backend = (os.getenv("SECRETS_BACKEND") or BACKEND_ENV).strip().lower()

    if backend not in _BACKENDS_VALIDOS:
        raise ValueError(
            f"SECRETS_BACKEND no soportado: {backend!r}. Usa {BACKEND_ENV!r} o {BACKEND_AZURE_KEYVAULT!r}."
        )
    return backend


def ttl_cache_segundos() -> float:
    """Segundos de validez de la caché; 0 desactiva la caché."""
    crudo = (os.getenv("SECRETS_CACHE_TTL") or "").strip()
    if not crudo:
        return DEFAULT_CACHE_TTL_SEGUNDOS
    try:
        return max(0.0, float(crudo))
    except ValueError:
        return DEFAULT_CACHE_TTL_SEGUNDOS


def limpiar_cache() -> None:
    """Vacía la caché de secretos (usada al rotar un valor y por las pruebas)."""
    with _bloqueo:
        _cache.clear()


def obtener_vault_url() -> str:
    """URL del Azure Key Vault. Requerido en modo azure-keyvault."""
    vault_url = (os.getenv("AZURE_KEYVAULT_URL") or "").strip()
    if not vault_url:
        vault_name = (os.getenv("AZURE_KEYVAULT_NAME") or "").strip()
        if vault_name:
            vault_url = f"https://{vault_name}.vault.azure.net"
    if not vault_url:
        raise SecretoNoDisponibleError(
            "SECRETS_BACKEND=azure-keyvault requiere AZURE_KEYVAULT_URL o AZURE_KEYVAULT_NAME. "
            "Ejemplo: https://foundry-vault1.vault.azure.net o cambia a SECRETS_BACKEND=env."
        )
    return vault_url.rstrip("/") + "/"


def obtener_secret_client():
    """Retorna el cliente autenticado de Azure Key Vault (singleton o inyectable)."""
    global _secret_client_global
    if _secret_client_global is None:
        from azure.keyvault.secrets import SecretClient

        vault_url = obtener_vault_url()
        credencial = obtener_credencial_azure()
        _secret_client_global = SecretClient(vault_url=vault_url, credential=credencial)
    return _secret_client_global


def _leer_desde_vault(nombre: str) -> str:
    """Descarga el secreto directamente desde Azure Key Vault."""
    cliente = obtener_secret_client()
    nombre_en_vault = SECRETS_EN_VAULT[nombre]
    secreto_obtenido = cliente.get_secret(nombre_en_vault)
    if secreto_obtenido.value is None:
        raise SecretoNoDisponibleError(f"El secreto {nombre_en_vault!r} no contiene un valor válido.")
    return secreto_obtenido.value


def _leer_con_cache(nombre: str) -> str:
    """Lee desde Vault reutilizando el valor mientras no venza el TTL."""
    ttl = ttl_cache_segundos()
    ahora = time.monotonic()

    if ttl > 0:
        with _bloqueo:
            entrada = _cache.get(nombre)
            if entrada and entrada[0] > ahora:
                return entrada[1]

    valor = _leer_desde_vault(nombre)

    if ttl > 0:
        with _bloqueo:
            _cache[nombre] = (ahora + ttl, valor)
    return valor


def obtener_secreto(nombre: str) -> str | None:
    """
    Devuelve el valor del secreto según el backend activo, o None si no existe.

    En modo azure-keyvault, las variables que no están en SECRETS_EN_VAULT se
    leen del entorno. Un 404 de Key Vault se traduce en None (secreto no configurado).
    Cualquier otro error de permisos o red lanza SecretoNoDisponibleError.
    """
    if backend_activo() == BACKEND_ENV or nombre not in SECRETS_EN_VAULT:
        valor = os.getenv(nombre)
        return valor or None

    try:
        # Una ausencia cacheada (valor vacio) tambien recurre al entorno.
        return _leer_con_cache(nombre) or os.getenv(nombre) or None
    except SecretoNoDisponibleError:
        raise
    except Exception as error:
        # Detectar 404 (ResourceNotFoundError)
        codigo = getattr(error, "status_code", getattr(error, "status", None))
        if codigo == 404 or "ResourceNotFound" in type(error).__name__:
            # Se cachea la ausencia (valor vacio) para no consultar Key Vault en cada uso de un secreto opcional.
            ttl = ttl_cache_segundos()
            if ttl > 0:
                with _bloqueo:
                    _cache[nombre] = (time.monotonic() + ttl, "")
            # Sin el secreto en Key Vault se admite el valor del entorno (p. ej. .env local con claves de prueba).
            return os.getenv(nombre) or None
        raise SecretoNoDisponibleError(
            f"No se pudo leer {SECRETS_EN_VAULT[nombre]!r} desde Azure Key Vault "
            f"({type(error).__name__}). Revisa AZURE_KEYVAULT_URL y los permisos RBAC (Key Vault Secrets Officer)."
        ) from error


def requerir_secreto(nombre: str, pista: str = "") -> str:
    """Como `obtener_secreto` pero falla con un mensaje accionable si falta."""
    valor = obtener_secreto(nombre)
    if not valor:
        raise SecretoNoDisponibleError(f"{nombre} no está configurado. {pista}".strip())
    return valor
