"""
Callback hacia n8n tras una decision de curaduria (aprobado/rechazado).

n8n recibe el paquete en un Webhook y decide que hacer (publicar, avisar por Slack o correo...).
La funcion nunca lanza excepciones: si n8n no responde, la decision humana igual queda guardada.

Variables de entorno (opcionales):
  N8N_APPROVAL_WEBHOOK_URL  URL del Webhook de n8n; sin ella el callback queda desactivado
  N8N_CALLBACK_SECRET       Si existe, se envia en la cabecera X-Webhook-Secret (Header Auth de n8n)
  N8N_CALLBACK_TIMEOUT      Segundos de espera (por defecto 15)
  N8N_INGEST_WEBHOOK_URL    Webhook de entrada de n8n (por defecto http://localhost:5678/webhook/linkedin-events)
  N8N_INGEST_TIMEOUT        Segundos de espera al enviar un lote (por defecto 300; incluye el LLM)
"""
import os
from typing import Optional

import httpx

from src.config.logging_utils import log_evento, obtener_logger
from src.config.secrets import obtener_secreto

LOGGER = obtener_logger("communitylab.n8n")


def url_callback() -> Optional[str]:
    return (obtener_secreto("N8N_APPROVAL_WEBHOOK_URL") or "").strip() or None


URL_INGESTA_POR_DEFECTO = "http://localhost:5678/webhook/linkedin-events"


def url_ingesta() -> str:
    return (obtener_secreto("N8N_INGEST_WEBHOOK_URL") or "").strip() or URL_INGESTA_POR_DEFECTO


def lote_a_eventos(lote) -> list[dict]:
    """Convierte un lote validado al formato de eventos que normaliza el workflow de n8n."""
    return [
        {
            "id": i.id,
            "authorName": i.autor,
            "comment": i.texto,
            "createdAt": i.metadata_origen.fecha,
        }
        for i in lote.interacciones
    ]


def enviar_lote_a_n8n(lote) -> dict:
    """
    Envia el lote al webhook de entrada de n8n. n8n lo normaliza, llama a la API de Azure y devuelve
    su respuesta (con el paquete generado). Devuelve {'status': 'enviado'|'error', ...}; nunca lanza.
    """
    url = url_ingesta()
    eventos = lote_a_eventos(lote)
    if not eventos:
        return {"status": "error", "detalle": "El lote no tiene interacciones validas para enviar"}
    cabeceras = {"Content-Type": "application/json"}
    secreto = (obtener_secreto("N8N_CALLBACK_SECRET") or "").strip()
    if secreto:
        cabeceras["X-Webhook-Secret"] = secreto
    try:
        timeout = float(os.getenv("N8N_INGEST_TIMEOUT", "300"))
        respuesta = httpx.post(url, json=eventos, headers=cabeceras, timeout=timeout)
        respuesta.raise_for_status()
        log_evento(LOGGER, "lote enviado a n8n", eventos=len(eventos), http=respuesta.status_code)
        try:
            cuerpo = respuesta.json()
        except ValueError:
            cuerpo = {"texto": respuesta.text[:300]}
        return {"status": "enviado", "http": respuesta.status_code, "enviados": len(eventos),
                "url": url, "respuesta": cuerpo}
    except Exception as error:
        log_evento(LOGGER, "no se pudo enviar el lote a n8n", error=str(error)[:300])
        return {"status": "error", "detalle": str(error)[:300], "url": url}


def resultado_desde_paquete(paquete, periodo_referencia: str, origen: str = "n8n") -> dict:
    """Arma el estado que usa el panel para revisar un paquete ya generado fuera de el."""
    from src.ingestion.models import LoteInteracciones

    return {
        "lote": LoteInteracciones(origen_comunidad=origen, periodo_referencia=periodo_referencia, interacciones=[]),
        "rechazados": [],
        "analisis": list(getattr(paquete, "analisis_por_interaccion", None) or []),
        "activos_generados": [],
        "paquete_final": paquete,
        "storage_resultado": (
            paquete.almacenamiento_azure.model_dump() if paquete.almacenamiento_azure else {"status": "sin_datos"}
        ),
    }


def construir_carga(paquete, periodo_referencia: str, estado: str, revisor: str, comentarios: Optional[str]) -> dict:
    """Carga JSON que recibe n8n: la decision y el paquete completo."""
    from src.storage.revision import titulo_del_paquete

    return {
        "evento": "decision_curaduria",
        "estado_decision": estado,
        "revisor": revisor,
        "comentarios": comentarios,
        "periodo_referencia": periodo_referencia,
        "titulo": titulo_del_paquete(paquete),
        "paquete": paquete.model_dump(mode="json"),
    }


def notificar_decision(paquete, periodo_referencia: str, estado: str, revisor: str,
                       comentarios: Optional[str] = None) -> dict:
    """Envia la decision a n8n. Devuelve {'status': 'enviado'|'omitido'|'error', ...}."""
    url = url_callback()
    if not url:
        return {"status": "omitido", "detalle": "N8N_APPROVAL_WEBHOOK_URL no configurada"}
    cabeceras = {"Content-Type": "application/json"}
    secreto = (obtener_secreto("N8N_CALLBACK_SECRET") or "").strip()
    if secreto:
        cabeceras["X-Webhook-Secret"] = secreto
    try:
        timeout = float(os.getenv("N8N_CALLBACK_TIMEOUT", "15"))
        carga = construir_carga(paquete, periodo_referencia, estado, revisor, comentarios)
        respuesta = httpx.post(url, json=carga, headers=cabeceras, timeout=timeout)
        respuesta.raise_for_status()
        log_evento(LOGGER, "decision enviada a n8n", estado=estado, http=respuesta.status_code)
        try:
            cuerpo = respuesta.json()
        except ValueError:
            cuerpo = respuesta.text[:300]
        return {"status": "enviado", "http": respuesta.status_code, "respuesta": cuerpo}
    except Exception as error:
        log_evento(LOGGER, "no se pudo avisar a n8n", error=str(error)[:300])
        return {"status": "error", "detalle": str(error)[:300]}
