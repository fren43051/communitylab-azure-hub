"""
Gestión del ciclo de revisión humana sobre un PaqueteDistribucion.
Aplica la decisión del curador (aprobar/rechazar) y actualiza el paquete,
re-persistiendo en Azure Blob Storage para dejar registro de auditoría de la decisión.
"""
from datetime import datetime, timezone

from src.ingestion.models import AlmacenamientoAzure, PaqueteDistribucion, HumanReviewControl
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
    return resultado
