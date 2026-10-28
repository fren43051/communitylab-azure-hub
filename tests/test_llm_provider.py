"""Proveedor LLM: Claude en Microsoft Foundry (`azure-claude`) y lectura de respuestas en bloques."""
import pytest

from src.graph import llm_provider
from src.graph.nodes import _texto_de_respuesta


@pytest.fixture
def entorno_claude(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "azure-claude")
    monkeypatch.delenv("AZURE_CLAUDE_DEPLOYMENT", raising=False)
    monkeypatch.delenv("AZURE_CLAUDE_ENDPOINT", raising=False)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://recurso.cognitiveservices.azure.com/")
    monkeypatch.setattr(
        llm_provider, "obtener_secreto",
        lambda nombre: "clave-falsa" if nombre == "AZURE_OPENAI_API_KEY" else None,
    )


def test_nombre_modelo_activo_es_claude_sonnet_5(entorno_claude):
    assert llm_provider.nombre_modelo_activo() == "claude-sonnet-5"


def test_deployment_de_claude_se_puede_cambiar(entorno_claude, monkeypatch):
    monkeypatch.setenv("AZURE_CLAUDE_DEPLOYMENT", "claude-otro")
    assert llm_provider.nombre_modelo_activo() == "claude-otro"


def test_endpoint_usa_la_ruta_anthropic_del_recurso(entorno_claude, monkeypatch):
    assert llm_provider._endpoint_claude_foundry("https://recurso.cognitiveservices.azure.com/") == (
        "https://recurso.cognitiveservices.azure.com/anthropic"
    )
    assert llm_provider._endpoint_claude_foundry("https://r.services.ai.azure.com/anthropic") == (
        "https://r.services.ai.azure.com/anthropic"
    )
    monkeypatch.setenv("AZURE_CLAUDE_ENDPOINT", "https://otro.services.ai.azure.com")
    assert llm_provider._endpoint_claude_foundry("https://recurso.cognitiveservices.azure.com/") == (
        "https://otro.services.ai.azure.com/anthropic"
    )


def test_get_llm_claude_no_envia_temperatura(entorno_claude):
    llm = llm_provider.get_llm(temperature=0.4)
    assert llm.model == "claude-sonnet-5"
    assert llm.temperature is None
    assert str(llm.anthropic_api_url).rstrip("/") == "https://recurso.cognitiveservices.azure.com/anthropic"


def test_get_llm_claude_sin_clave_falla_con_mensaje_claro(entorno_claude, monkeypatch):
    monkeypatch.setattr(llm_provider, "obtener_secreto", lambda nombre: None)
    with pytest.raises(ValueError, match="AZURE_OPENAI_API_KEY"):
        llm_provider.get_llm()


def test_texto_de_respuesta_acepta_texto_y_bloques():
    assert _texto_de_respuesta('{"a": 1}') == '{"a": 1}'
    bloques = [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": '{"a": '}, {"type": "text", "text": "1}"}]
    assert _texto_de_respuesta(bloques) == '{"a": 1}'
    assert _texto_de_respuesta(None) == ""
