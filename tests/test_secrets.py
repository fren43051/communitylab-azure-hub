"""
Pruebas del gestor de secretos (src/config/secrets.py) para Azure Key Vault,
más la comprobación de que los consumidores del proyecto pasan por ese punto único.

Todas son offline: el cliente de Azure Key Vault se sustituye por un doble, de modo que
la suite no depende de la red ni de credenciales reales.
"""
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException

from src.config import secrets as gestor
from src.config.secrets import (
    BACKEND_ENV,
    BACKEND_AZURE_KEYVAULT,
    SECRETS_EN_VAULT,
    SecretoNoDisponibleError,
    backend_activo,
    obtener_secreto,
    requerir_secreto,
    ttl_cache_segundos,
)

VAULT_URL_FALSA = "https://foundry-vault-falso.vault.azure.net/"


class FakeSecret:
    def __init__(self, value: str):
        self.value = value


class FakeKeyVaultClient:
    """Doble de SecretClient de Azure Key Vault que registra las llamadas para verificar la caché."""

    def __init__(self, valores: dict[str, str] | None = None, falla: Exception | None = None):
        self.valores = valores or {}
        self.falla = falla
        self.llamadas: list[str] = []

    def get_secret(self, secret_name: str, **kwargs):
        self.llamadas.append(secret_name)
        if self.falla:
            raise self.falla
        if secret_name not in self.valores:
            raise LookupError(f"Secreto inexistente en Azure Key Vault: {secret_name}")
        return FakeSecret(self.valores[secret_name])


@pytest.fixture
def vault(monkeypatch):
    """Activa el backend de Azure Key Vault con un cliente doble inyectado."""
    def activar(valores: dict[str, str] | None = None, falla: Exception | None = None, ttl: str = "300"):
        cliente = FakeKeyVaultClient(valores, falla)
        monkeypatch.setenv("SECRETS_BACKEND", BACKEND_AZURE_KEYVAULT)
        monkeypatch.setenv("AZURE_KEYVAULT_URL", VAULT_URL_FALSA)
        monkeypatch.setenv("SECRETS_CACHE_TTL", ttl)
        monkeypatch.setattr(gestor, "obtener_secret_client", lambda: cliente)
        gestor.limpiar_cache()
        return cliente
    return activar


# =====================================================================
# 1. BACKENDS Y CONFIGURACION
# =====================================================================

def test_backend_por_defecto_es_entorno(monkeypatch):
    monkeypatch.delenv("SECRETS_BACKEND", raising=False)
    assert backend_activo() == BACKEND_ENV


def test_backend_invalido_falla_de_forma_explicita(monkeypatch):
    monkeypatch.setenv("SECRETS_BACKEND", "hashicorp")
    with pytest.raises(ValueError, match="SECRETS_BACKEND no soportado"):
        backend_activo()


def test_ttl_por_defecto_y_personalizado(monkeypatch):
    monkeypatch.delenv("SECRETS_CACHE_TTL", raising=False)
    assert ttl_cache_segundos() == gestor.DEFAULT_CACHE_TTL_SEGUNDOS

    monkeypatch.setenv("SECRETS_CACHE_TTL", "45")
    assert ttl_cache_segundos() == 45.0

    monkeypatch.setenv("SECRETS_CACHE_TTL", "no-es-numero")
    assert ttl_cache_segundos() == gestor.DEFAULT_CACHE_TTL_SEGUNDOS


# =====================================================================
# 2. LECTURA DESDE AZURE KEY VAULT
# =====================================================================

def test_lectura_desde_vault_obtiene_valor(vault, monkeypatch):
    vault({"communitylab-webhook-secret": "valor-real-del-vault"})
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)

    assert obtener_secreto("WEBHOOK_SECRET") == "valor-real-del-vault"


def test_cache_evita_llamadas_repetidas_al_vault(vault, monkeypatch):
    cliente = vault({"communitylab-azure-openai-key": "sk-azure-falsa"}, ttl="300")
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)

    assert obtener_secreto("AZURE_OPENAI_API_KEY") == "sk-azure-falsa"
    assert obtener_secreto("AZURE_OPENAI_API_KEY") == "sk-azure-falsa"
    assert len(cliente.llamadas) == 1
    assert cliente.llamadas[0] == "communitylab-azure-openai-key"


def test_ttl_cero_desactiva_la_cache(vault, monkeypatch):
    cliente = vault({"communitylab-azure-openai-key": "sk-azure-falsa"}, ttl="0")
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)

    obtener_secreto("AZURE_OPENAI_API_KEY")
    obtener_secreto("AZURE_OPENAI_API_KEY")
    assert len(cliente.llamadas) == 2


def test_limpiar_cache_fuerza_nueva_lectura(vault, monkeypatch):
    cliente = vault({"communitylab-webhook-secret": "version-1"}, ttl="300")
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)

    assert obtener_secreto("WEBHOOK_SECRET") == "version-1"
    cliente.valores["communitylab-webhook-secret"] = "version-2"
    assert obtener_secreto("WEBHOOK_SECRET") == "version-1"

    gestor.limpiar_cache()
    assert obtener_secreto("WEBHOOK_SECRET") == "version-2"


def test_falta_vault_url_da_error_accionable(vault):
    import os

    vault({"communitylab-webhook-secret": "irrelevante"})
    os.environ.pop("AZURE_KEYVAULT_URL", None)
    os.environ.pop("AZURE_KEYVAULT_NAME", None)

    with pytest.raises(SecretoNoDisponibleError, match="AZURE_KEYVAULT_URL"):
        gestor.obtener_vault_url()


def test_fallo_de_vault_no_degrada_a_texto_plano(vault, monkeypatch):
    vault(falla=RuntimeError("sin ruta a Azure Key Vault"))
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "valor-en-claro-que-no-debe-usarse")

    with pytest.raises(SecretoNoDisponibleError, match="No se pudo leer"):
        obtener_secreto("AZURE_OPENAI_API_KEY")


def test_secreto_no_aprovisionado_devuelve_none(vault, monkeypatch):
    class Error404(Exception):
        status_code = 404

    vault(falla=Error404("ResourceNotFound"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert obtener_secreto("OPENAI_API_KEY") is None


def test_secreto_ausente_se_cachea_y_no_repite_la_consulta(vault, monkeypatch):
    class Error404(Exception):
        status_code = 404

    cliente = vault(falla=Error404("ResourceNotFound"), ttl="300")
    monkeypatch.delenv("N8N_APPROVAL_WEBHOOK_URL", raising=False)

    assert obtener_secreto("N8N_APPROVAL_WEBHOOK_URL") is None
    assert obtener_secreto("N8N_APPROVAL_WEBHOOK_URL") is None
    assert len(cliente.llamadas) == 1

    gestor.limpiar_cache()
    assert obtener_secreto("N8N_APPROVAL_WEBHOOK_URL") is None
    assert len(cliente.llamadas) == 2


def test_secreto_ausente_no_se_cachea_con_ttl_cero(vault, monkeypatch):
    class Error404(Exception):
        status_code = 404

    cliente = vault(falla=Error404("ResourceNotFound"), ttl="0")
    monkeypatch.delenv("N8N_APPROVAL_WEBHOOK_URL", raising=False)

    obtener_secreto("N8N_APPROVAL_WEBHOOK_URL")
    obtener_secreto("N8N_APPROVAL_WEBHOOK_URL")
    assert len(cliente.llamadas) == 2


def test_variable_no_gestionada_por_vault_se_lee_del_entorno(vault, monkeypatch):
    cliente = vault({})
    monkeypatch.setenv("LLM_PROVIDER", "azure")

    assert obtener_secreto("LLM_PROVIDER") == "azure"
    assert cliente.llamadas == []


# =====================================================================
# 3. requerir_secreto
# =====================================================================

def test_requerir_secreto_devuelve_valor(monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "valor-presente")
    assert requerir_secreto("WEBHOOK_SECRET", "Definela en Vault.") == "valor-presente"


def test_requerir_secreto_incluye_la_pista(monkeypatch):
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    with pytest.raises(SecretoNoDisponibleError, match="Cárgala en Azure Key Vault"):
        requerir_secreto("AZURE_OPENAI_API_KEY", "Cárgala en Azure Key Vault.")


# =====================================================================
# 4. LOS CONSUMIDORES PASAN POR EL RESOLVER
# =====================================================================

def test_webhook_autoriza_con_el_secreto_del_resolver(monkeypatch):
    import api.webhooks as webhooks

    monkeypatch.setattr(webhooks, "obtener_secreto", lambda nombre: "valor-del-vault")

    webhooks.validar_secreto_webhook("valor-del-vault")

    with pytest.raises(HTTPException) as error:
        webhooks.validar_secreto_webhook("valor-equivocado")
    assert error.value.status_code == 401


def test_webhook_sin_secreto_configurado_falla(monkeypatch):
    import api.webhooks as webhooks

    monkeypatch.setattr(webhooks, "obtener_secreto", lambda nombre: None)

    with pytest.raises(RuntimeError, match="WEBHOOK_SECRET no está configurado"):
        webhooks.validar_secreto_webhook("cualquier-cosa")


def test_todas_las_api_keys_de_proveedor_estan_mapeadas():
    assert {"AZURE_OPENAI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "WEBHOOK_SECRET"} <= set(SECRETS_EN_VAULT)
    assert all(nombre.startswith("communitylab-") for nombre in SECRETS_EN_VAULT.values())
