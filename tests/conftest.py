"""
Aislamiento de la suite de pruebas.

Estas asignaciones se ejecutan al importar el conftest, es decir ANTES de que
cualquier módulo del proyecto ejecute su `load_dotenv()`. Como python-dotenv no
sobreescribe variables ya presentes (override=False), un .env real del
desarrollador nunca filtra credenciales a las pruebas, y la suite tampoco
necesita red ni Azure Key Vault para pasar en un clon limpio.
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

SECRETO_WEBHOOK_DE_PRUEBA = "secreto-de-prueba-no-usar-en-produccion"

os.environ["SECRETS_BACKEND"] = "env"
os.environ["SECRETS_CACHE_TTL"] = "0"
os.environ["WEBHOOK_SECRET"] = SECRETO_WEBHOOK_DE_PRUEBA
os.environ["WEBHOOK_MAX_ITEMS"] = "100"
os.environ["KB_ENABLED"] = "false"
os.environ["MEMORY_ENABLED"] = "false"
os.environ["FAQ_AGENTE"] = "false"
os.environ["LLM_PROVIDER"] = "anthropic"
os.environ["ANTHROPIC_API_KEY"] = "sk-ant-falsa-solo-para-pruebas"
os.environ.pop("AZURE_KEYVAULT_URL", None)
os.environ.pop("AZURE_KEYVAULT_NAME", None)

import pytest

from src.config import secrets as gestor_secretos


@pytest.fixture(autouse=True)
def aislar_base_de_datos(monkeypatch, tmp_path):
    """Cada prueba usa su propio SQLite temporal: nunca toca data/communitylab.db ni PostgreSQL."""
    from src.storage import azure_db

    monkeypatch.setattr(azure_db, "DB_PATH", tmp_path / "prueba.db")
    monkeypatch.delenv("DB_CONNECTION_STRING", raising=False)
    yield


@pytest.fixture(autouse=True)
def reiniciar_limite_de_peticiones(monkeypatch):
    """El contador del límite de peticiones del webhook empieza vacío en cada prueba."""
    from api import webhooks

    monkeypatch.delenv("WEBHOOK_RATE_LIMIT_POR_MIN", raising=False)
    webhooks._PETICIONES.clear()
    yield
    webhooks._PETICIONES.clear()


@pytest.fixture(autouse=True)
def aislar_secretos(monkeypatch):
    """Fuerza el backend de entorno en cada prueba y vacía la caché de secretos."""
    monkeypatch.setenv("SECRETS_BACKEND", "env")
    monkeypatch.setenv("SECRETS_CACHE_TTL", "0")
    monkeypatch.setenv("WEBHOOK_SECRET", SECRETO_WEBHOOK_DE_PRUEBA)
    monkeypatch.delenv("AZURE_KEYVAULT_URL", raising=False)
    monkeypatch.delenv("AZURE_KEYVAULT_NAME", raising=False)
    gestor_secretos.limpiar_cache()
    yield
    gestor_secretos.limpiar_cache()
