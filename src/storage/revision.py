"""
Gestión del ciclo de revisión humana sobre un PaqueteDistribucion.
Aplica la decisión del curador (aprobar/rechazar) y actualiza el paquete,
re-persistiendo en Azure Blob Storage para dejar registro de auditoría de la decisión.
"""
from datetime import datetime, timezone

from src.ingestion.models import AlmacenamientoAzure, PaqueteDistribucion, HumanReviewControl
from src.knowledge.base_conocimiento import publicar_aprobado
from src.integraciones.n8n import notificar_decision
from src.knowledge.memoria_agente import recordar_decision
from src.storage.azure_db import persistir_en_db
from src.storage.azure_storage import subir_paquete_a_storage


def aplicar_decision_revision(
    paquete: PaqueteDistribucion,
    estado_decision: str,
    revisor: str,
    comentarios: str | None = None,
) -> PaqueteDistribucion:
    """
    Aplica una decisión de revisión humana (aprobado/rechazado) sobre el paquete,
    incrementando el número de revisión si ya había una decisión previa.
    """
    revision_anterior = paquete.control_revision_humana.numero_revision
    nueva_revision = (
        revision_anterior + 1
        if paquete.control_revision_humana.estado_decision != "pendiente"
        else revision_anterior
    )

    paquete.control_revision_humana = HumanReviewControl(
        numero_revision=nueva_revision,
        estado_decision=estado_decision,
        revisor=revisor,
        fecha_decision=datetime.now(timezone.utc),
        comentarios=comentarios,
    )
    return paquete


def titulo_del_paquete(paquete: PaqueteDistribucion) -> str:
    activos = paquete.activos_distribucion_generados
    if activos.post_linkedin:
        return activos.post_linkedin.titulo
    if activos.destaque_newsletter_semanal:
        return activos.destaque_newsletter_semanal.titular
    if activos.sugerencia_contenido_faq:
        return activos.sugerencia_contenido_faq.tema
    return "paquete sin activos"


def registrar_aprendizaje(
    paquete: PaqueteDistribucion,
    periodo_referencia: str,
    estado_decision: str,
    revisor: str,
    comentarios: str | None = None,
) -> dict:
    """
    Cierra el ciclo de aprendizaje del agente: lo aprobado se indexa en la base de conocimiento
    y cada decision (aprobada o rechazada) queda en la memoria del curador. Ademas avisa a n8n
    (si hay webhook configurado) para que publique o notifique. Nunca lanza excepciones.
    """
    conocimiento = (
        publicar_aprobado(paquete, periodo_referencia, revisor, comentarios)
        if estado_decision == "aprobado"
        else {"status": "omitido", "detalle": "solo se indexa lo aprobado", "documentos": 0}
    )
    memoria = recordar_decision(revisor, estado_decision, titulo_del_paquete(paquete), comentarios)
    n8n = notificar_decision(paquete, periodo_referencia, estado_decision, revisor, comentarios)
    return {"base_conocimiento": conocimiento, "memoria": memoria, "n8n": n8n}


def persistir_decision_en_storage(
    paquete: PaqueteDistribucion,
    periodo_referencia: str,
    sufijo: str = "aprobado",
) -> dict:
    """
    Re-sube el paquete actualizado (con la decisión de revisión aplicada) a Azure Blob Storage,
    dejando trazabilidad de que la versión final incluye la aprobación/rechazo humano.
    """
    resultado = subir_paquete_a_storage(
        paquete,
        periodo_referencia=periodo_referencia,
        sufijo=sufijo,
    )
    paquete.almacenamiento_azure = AlmacenamientoAzure(**resultado)
    # La decision humana tambien queda en la base (actualiza la fila del borrador, mismo id de lote).
    resultado["base_de_datos"] = persistir_en_db(paquete, periodo_referencia, con_interacciones=False)
    return resultado
