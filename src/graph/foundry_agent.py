"""
Cliente del agente de Azure AI Foundry para CommunityLab.

Conecta con un agente publicado en Foundry (instrucciones, herramientas, base de
conocimiento y memoria ya configuradas en el portal) mediante `azure-ai-projects`.

Autenticación: Microsoft Entra ID (Azure CLI en local / Managed Identity en Azure).
La API key del recurso NO es válida para `AIProjectClient`, por lo que no se usa.

Variables de entorno:
  FOUNDRY_PROJECT_ENDPOINT  Endpoint del proyecto Foundry.
  FOUNDRY_AGENT_NAME        Nombre del agente.

Permisos necesarios (RBAC) si el agente usa una base de conocimiento de Azure AI Search:
la identidad administrada del proyecto Foundry necesita los roles
`Search Index Data Reader` y `Search Service Contributor` sobre el servicio de búsqueda.
"""
import os
import re
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

ENDPOINT_POR_DEFECTO = "https://foundry-fabian.services.ai.azure.com/api/projects/proj-default"
AGENTE_POR_DEFECTO = "helpful-agent-g16y9rzhd8"


_PATRON_CITAS = re.compile(r"\u3010[^\u3011]*\u3011")


def limpiar_citas(texto: str) -> str:
    """Quita las marcas de cita del agente (por ejemplo 【7:0†source】), que rompen consolas cp1252."""
    return _PATRON_CITAS.sub("", texto or "").strip()


def _crear_credencial():
    """Azure CLI primero (desarrollo local); DefaultAzureCredential como respaldo (Managed Identity)."""
    from azure.identity import (
        AzureCliCredential,
        ChainedTokenCredential,
        DefaultAzureCredential,
    )

    return ChainedTokenCredential(
        AzureCliCredential(),
        DefaultAzureCredential(exclude_interactive_browser_credential=True),
    )


class FoundryAgentClient:
    """Envoltorio de sesión sobre un agente de Foundry. Úsalo como context manager."""

    def __init__(self, endpoint: Optional[str] = None, agent_name: Optional[str] = None):
        self.endpoint = endpoint or os.getenv("FOUNDRY_PROJECT_ENDPOINT") or ENDPOINT_POR_DEFECTO
        self.agent_name = agent_name or os.getenv("FOUNDRY_AGENT_NAME") or AGENTE_POR_DEFECTO
        self._credencial = None
        self._proyecto = None
        self._openai = None
        self._conversation_id: Optional[str] = None

    def __enter__(self) -> "FoundryAgentClient":
        from azure.ai.projects import AIProjectClient

        self._credencial = _crear_credencial()
        self._proyecto = AIProjectClient(
            endpoint=self.endpoint, credential=self._credencial, allow_preview=True,
        )
        self._openai = self._proyecto.get_openai_client(agent_name=self.agent_name)
        return self

    def __exit__(self, *exc) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        if self._proyecto is not None:
            self._proyecto.close()
        self._proyecto = None
        self._openai = None
        self._conversation_id = None

    @property
    def conversacion_id(self) -> Optional[str]:
        return self._conversation_id

    @conversacion_id.setter
    def conversacion_id(self, valor: Optional[str]) -> None:
        self._conversation_id = valor

    def nueva_conversacion(self) -> str:
        self._conversation_id = self._openai.conversations.create().id
        return self._conversation_id

    def preguntar(self, mensaje: str, nueva_conversacion: bool = False) -> str:
        """Envía un mensaje al agente y devuelve su texto. Conserva el hilo entre llamadas."""
        if self._openai is None:
            raise RuntimeError("Usa FoundryAgentClient como context manager (with ...).")
        if nueva_conversacion or self._conversation_id is None:
            self.nueva_conversacion()
        respuesta = self._openai.responses.create(
            conversation=self._conversation_id,
            input=[{"role": "user", "content": mensaje}],
        )
        return respuesta.output_text


def consultar_agente(mensaje: str, endpoint: Optional[str] = None, agent_name: Optional[str] = None) -> str:
    """Consulta de un solo turno (crea y cierra la sesión)."""
    with FoundryAgentClient(endpoint, agent_name) as cliente:
        return cliente.preguntar(mensaje)


@dataclass
class _Respuesta:
    content: str


class FoundryAgentLLM:
    """Adaptador mínimo compatible con LangChain: `invoke(messages)` -> objeto con `.content`.

    Cada invocación abre una conversación nueva (sin estado entre nodos del grafo).
    Los mensajes `system` y `user` se concatenan en un único turno para el agente.
    """

    def __init__(self, endpoint: Optional[str] = None, agent_name: Optional[str] = None):
        self.endpoint = endpoint
        self.agent_name = agent_name

    @staticmethod
    def _a_texto(mensajes) -> str:
        if isinstance(mensajes, str):
            return mensajes
        partes = []
        for m in mensajes:
            if isinstance(m, dict):
                rol, contenido = m.get("role", "user"), m.get("content", "")
            else:
                rol, contenido = getattr(m, "type", "user"), getattr(m, "content", "")
            partes.append(f"[{rol}]\n{contenido}")
        return "\n\n".join(partes)

    def invoke(self, mensajes) -> _Respuesta:
        with FoundryAgentClient(self.endpoint, self.agent_name) as cliente:
            return _Respuesta(content=cliente.preguntar(self._a_texto(mensajes), nueva_conversacion=True))
