"""Pruebas del callback CommunityLab -> n8n tras una decision de curaduria."""
import httpx
import pytest

from src.integraciones import n8n
from src.ingestion.models import (
    ActivosDistribucion, PaqueteDistribucion, PostLinkedIn, ResumenComunidad,
)
from src.storage.revision import registrar_aprendizaje

URL = "https://n8n.ejemplo.test/webhook/communitylab-aprobacion"


@pytest.fixture
def paquete():
    return PaqueteDistribucion(
        status="exito",
        resumen_comunidad=ResumenComunidad(
            total_interacciones_procesadas=1, registros_validos=1,
            sentimiento_predominante="Positivo", temas_principales=["empleo"],
        ),
        activos_distribucion_generados=ActivosDistribucion(
            post_linkedin=PostLinkedIn(
                titulo="Primer empleo gracias a la comunidad",
                cuerpo="Una integrante consiguio su primer empleo tras una sesion de la comunidad.",
                potencial_engagement="Alto", source_ids=["a1"],
            ),
        ),
    )


def test_sin_url_el_callback_se_omite(paquete, monkeypatch):
    monkeypatch.delenv("N8N_APPROVAL_WEBHOOK_URL", raising=False)
    assert n8n.notificar_decision(paquete, "2026-10-24", "aprobado", "ana")["status"] == "omitido"


def test_envia_decision_con_secreto_y_paquete(paquete, monkeypatch):
    monkeypatch.setenv("N8N_APPROVAL_WEBHOOK_URL", URL)
    monkeypatch.setenv("N8N_CALLBACK_SECRET", "s3creto")
    capturado = {}

    def falso_post(url, json=None, headers=None, timeout=None):
        capturado.update(url=url, json=json, headers=headers)
        return httpx.Response(200, json={"recibido": True}, request=httpx.Request("POST", url))

    monkeypatch.setattr(n8n.httpx, "post", falso_post)
    res = n8n.notificar_decision(paquete, "2026-10-24", "aprobado", "ana", "ok")

    assert res["status"] == "enviado" and res["respuesta"] == {"recibido": True}
    assert capturado["url"] == URL
    assert capturado["headers"]["X-Webhook-Secret"] == "s3creto"
    assert capturado["json"]["estado_decision"] == "aprobado"
    assert capturado["json"]["titulo"] == "Primer empleo gracias a la comunidad"
    assert capturado["json"]["paquete"]["activos_distribucion_generados"]["post_linkedin"]["source_ids"] == ["a1"]


def test_error_de_red_no_lanza_excepcion(paquete, monkeypatch):
    monkeypatch.setenv("N8N_APPROVAL_WEBHOOK_URL", URL)

    def falla(*args, **kwargs):
        raise httpx.ConnectError("sin conexion")

    monkeypatch.setattr(n8n.httpx, "post", falla)
    res = n8n.notificar_decision(paquete, "2026-10-24", "rechazado", "ana", "motivo")
    assert res["status"] == "error"


def test_n8n_responde_500_se_reporta_como_error(paquete, monkeypatch):
    monkeypatch.setenv("N8N_APPROVAL_WEBHOOK_URL", URL)
    monkeypatch.delenv("N8N_CALLBACK_SECRET", raising=False)
    monkeypatch.setattr(
        n8n.httpx, "post",
        lambda url, **kw: httpx.Response(500, request=httpx.Request("POST", url)),
    )
    assert n8n.notificar_decision(paquete, "2026-10-24", "aprobado", "ana")["status"] == "error"


def test_registrar_aprendizaje_incluye_resultado_de_n8n(paquete, monkeypatch):
    monkeypatch.delenv("N8N_APPROVAL_WEBHOOK_URL", raising=False)
    resultado = registrar_aprendizaje(paquete, "2026-10-24", "rechazado", "ana", "tono")
    assert resultado["n8n"]["status"] == "omitido"
    assert {"base_conocimiento", "memoria", "n8n"} <= set(resultado)
