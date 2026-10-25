"""
Memoria a largo plazo por curador sobre el Memory Store de Foundry del agente.

Cada curador tiene su propio `scope` (`curador:<alias>`), de modo que las preferencias de
tono y los motivos de rechazo se conservan entre sesiones y se reutilizan al generar contenido.
Todas las funciones degradan sin lanzar excepciones.

Variables de entorno (opcionales):
  MEMORY_ENABLED       "false" desactiva la memoria
  FOUNDRY_MEMORY_STORE Nombre del memory store (por defecto el del agente)
"""
import os
import re
from typing import Optional

from src.config.logging_utils import log_evento, obtener_logger

LOGGER = obtener_logger("communitylab.memoria")

STORE_POR_DEFECTO = "MemoryStore-frosty_picture_fdr9jyfpqz"


def memoria_activa() -> bool:
    return os.getenv("MEMORY_ENABLED", "true").lower().strip() not in ("0", "false", "no", "off")


def scope_curador(alias: Optional[str]) -> str:
    limpio = re.sub(r"[^a-z0-9_-]", "-", (alias or "").strip().lower()).strip("-") or "equipo"
    return f"curador-{limpio}"


def _store() -> str:
    return os.getenv("FOUNDRY_MEMORY_STORE") or STORE_POR_DEFECTO


def _proyecto():
    from azure.ai.projects import AIProjectClient

    from src.graph.foundry_agent import ENDPOINT_POR_DEFECTO, _crear_credencial

    endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT") or ENDPOINT_POR_DEFECTO
    return AIProjectClient(endpoint=endpoint, credential=_crear_credencial(), allow_preview=True)


def texto_decision(estado: str, titulo: str, comentarios: Optional[str]) -> str:
    base = f"El curador {estado} el contenido «{titulo[:120]}»."
    if comentarios and comentarios.strip():
        base += f" Motivo o indicaciones: {comentarios.strip()[:500]}"
    return base


def recordar_decision(alias: Optional[str], estado: str, titulo: str, comentarios: Optional[str]) -> dict:
    """Guarda una decision de curaduria (aprobado/rechazado) como memoria del curador."""
    if not memoria_activa():
        return {"status": "omitido"}
    try:
        with _proyecto() as proyecto:
            item = proyecto.beta.memory_stores.create_memory(
                _store(), scope=scope_curador(alias),
                content=texto_decision(estado, titulo, comentarios), kind="user_profile",
            )
        log_evento(LOGGER, "decision guardada en la memoria", scope=scope_curador(alias), estado=estado)
        return {"status": "guardado", "id": getattr(item, "memory_id", None) or getattr(item, "id", None)}
    except Exception as error:
        log_evento(LOGGER, "no se pudo guardar en la memoria", error=str(error)[:300])
        return {"status": "error", "detalle": str(error)[:300]}


def recuperar_memorias(alias: Optional[str], consulta: str, max_items: int = 5) -> list[str]:
    """Busca las memorias del curador mas relevantes para la consulta."""
    if not memoria_activa():
        return []
    try:
        with _proyecto() as proyecto:
            resultado = proyecto.beta.memory_stores.search_memories(
                _store(), scope=scope_curador(alias), items=consulta[:1500] or "preferencias",
            )
        textos = []
        for m in (resultado.memories or [])[:max_items]:
            item = getattr(m, "memory_item", None) or m
            contenido = getattr(item, "content", None) or (item.get("content") if hasattr(item, "get") else None)
            if contenido:
                textos.append(str(contenido))
        return textos
    except Exception as error:
        log_evento(LOGGER, "no se pudo leer la memoria", error=str(error)[:300])
        return []
