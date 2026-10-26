"""
Selector de proveedor LLM para CommunityLab en Microsoft Azure.

Permite alternar entre Azure OpenAI (predeterminado), OpenAI directo, Gemini y Claude
vía la variable de entorno `LLM_PROVIDER`, sin tocar el resto del código.
Las API keys y endpoints se resuelven a través del gestor centralizado de secretos
(`src.config.secrets.obtener_secreto`) consultando Azure Key Vault o el entorno local.
"""
import os
from dotenv import load_dotenv

from src.config.secrets import obtener_secreto

load_dotenv()


def _es_modelo_de_razonamiento(deployment: str) -> bool:
    """gpt-5* y la serie o* solo admiten la temperatura por defecto (1): no se debe enviar otra."""
    nombre = (deployment or "").lower()
    return nombre.startswith(("gpt-5", "o1", "o3", "o4"))


def nombre_modelo_activo() -> str:
    """Nombre real del modelo que atiende al proveedor activo (para auditar cada paquete)."""
    provider = os.getenv("LLM_PROVIDER", "azure").lower().strip()
    if provider in ("azure", "azure-openai", "azure_openai"):
        return os.getenv("AZURE_OPENAI_DEPLOYMENT") or "gpt-5-mini"
    if provider in ("foundry", "foundry-agent", "foundry_agent"):
        return f"foundry-agent:{os.getenv('FOUNDRY_AGENT_NAME') or 'helpful-agent-g16y9rzhd8'}"
    if provider == "openai":
        return os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    if provider == "gemini":
        return os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
    if provider == "anthropic":
        return os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")
    return provider


def get_llm(temperature: float = 0.4):
    provider = os.getenv("LLM_PROVIDER", "azure").lower().strip()

    if provider in ("azure", "azure-openai", "azure_openai"):
        from langchain_openai import AzureChatOpenAI

        api_key = obtener_secreto("AZURE_OPENAI_API_KEY")
        endpoint = obtener_secreto("AZURE_OPENAI_ENDPOINT") or os.getenv("AZURE_OPENAI_ENDPOINT")
        deployment = (
            obtener_secreto("AZURE_OPENAI_DEPLOYMENT")
            or os.getenv("AZURE_OPENAI_DEPLOYMENT")
            or "gpt-5-mini"
        )
        api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")

        if not api_key or not endpoint:
            raise ValueError(
                "AZURE_OPENAI_API_KEY y AZURE_OPENAI_ENDPOINT no configuradas. "
                "Defínelas en Azure Key Vault o en el archivo .env"
            )

        kwargs = {}
        if not _es_modelo_de_razonamiento(deployment):
            kwargs["temperature"] = temperature
        else:
            # Menos tokens de razonamiento = respuestas ~2x mas rapidas (minimal | low | medium | high).
            # Vacio o "default" deja el valor del modelo.
            esfuerzo = os.getenv("LLM_REASONING_EFFORT", "low").strip().lower()
            if esfuerzo and esfuerzo != "default":
                kwargs["reasoning_effort"] = esfuerzo

        return AzureChatOpenAI(
            azure_endpoint=endpoint,
            azure_deployment=deployment,
            api_version=api_version,
            api_key=api_key,
            **kwargs,
        )

    elif provider in ("foundry", "foundry-agent", "foundry_agent"):
        from src.graph.foundry_agent import FoundryAgentLLM

        return FoundryAgentLLM()

    elif provider == "openai":
        from langchain_openai import ChatOpenAI

        api_key = obtener_secreto("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY no configurada. Defínela en Azure Key Vault o en el archivo .env")
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        return ChatOpenAI(
            model=model,
            temperature=temperature,
            api_key=api_key,
        )

    elif provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        api_key = obtener_secreto("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY no configurada. Defínela en Azure Key Vault o en el archivo .env")
        model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
        return ChatGoogleGenerativeAI(
            model=model,
            temperature=temperature,
            google_api_key=api_key,
        )

    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        api_key = obtener_secreto("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY no configurada. Defínela en Azure Key Vault o en el archivo .env")
        model = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")
        return ChatAnthropic(
            model=model,
            temperature=temperature,
            api_key=api_key,
        )

    else:
        raise ValueError(
            f"Proveedor LLM no soportado: {provider}. Usa 'azure', 'foundry', 'openai', 'gemini' o 'anthropic'."
        )
