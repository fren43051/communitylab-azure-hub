"""Pruebas del envio de lotes a n8n y de la recepcion de borradores para revision humana."""
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from src.integraciones import n8n
from src.ingestion.models import (
    ActivosDistribucion, Interaccion, LoteInteracciones, MetadataOrigen, PaqueteDistribucion,
    AnalisisInteraccion, PostLinkedIn, PuntuacionRelevancia, ResumenComunidad,
)
from src.storage import azure_storage

URL = "https://n8n.ejemplo.test/webhook/linkedin-events"


@pytest.fixture
def lote():
    return LoteInteracciones(
        origen_comunidad="Discord", periodo_referencia="2026-10-24",
        interacciones=[
            Interaccion(id="a1", autor="Ana", canal="#logros", tipo="otro", texto="Consegui mi primer empleo",
                        metadata_origen=MetadataOrigen(fecha="2026-10-24T10:00:00Z")),
            Interaccion(id="a2", autor="Luis", canal="#dudas", tipo="otro", texto="Como uso LangGraph?"),
        ],
    )


@pytest.fixture
def paquete():
    return PaqueteDistribucion(
        status="exito",
        resumen_comunidad=ResumenComunidad(
            total_interacciones_procesadas=2, registros_validos=2,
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


def test_lote_se_convierte_a_eventos_de_linkedin(lote):
    eventos = n8n.lote_a_eventos(lote)
    assert eventos[0] == {"id": "a1", "authorName": "Ana", "comment": "Consegui mi primer empleo",
                          "createdAt": "2026-10-24T10:00:00Z"}
    assert [e["id"] for e in eventos] == ["a1", "a2"]


def test_enviar_lote_usa_la_url_configurada_y_devuelve_la_respuesta(lote, paquete, monkeypatch):
    monkeypatch.setenv("N8N_INGEST_WEBHOOK_URL", URL)
    capturado = {}

    def falso_post(url, json=None, headers=None, timeout=None):
        capturado.update(url=url, json=json)
        cuerpo = {"status": "procesado", "paquete": paquete.model_dump(mode="json")}
        return httpx.Response(200, json=cuerpo, request=httpx.Request("POST", url))

    monkeypatch.setattr(n8n.httpx, "post", falso_post)
    res = n8n.enviar_lote_a_n8n(lote)

    assert res["status"] == "enviado" and res["enviados"] == 2
    assert capturado["url"] == URL and len(capturado["json"]) == 2
    assert PaqueteDistribucion.model_validate(res["respuesta"]["paquete"]).status == "exito"


def test_enviar_lote_sin_url_usa_n8n_local(lote, monkeypatch):
    monkeypatch.delenv("N8N_INGEST_WEBHOOK_URL", raising=False)
    assert n8n.url_ingesta() == n8n.URL_INGESTA_POR_DEFECTO


def test_enviar_lote_con_error_de_red_no_lanza(lote, monkeypatch):
    def falla(*args, **kwargs):
        raise httpx.ConnectError("n8n apagado")

    monkeypatch.setattr(n8n.httpx, "post", falla)
    res = n8n.enviar_lote_a_n8n(lote)
    assert res["status"] == "error" and "n8n apagado" in res["detalle"]


def test_enviar_lote_vacio_no_llama_a_n8n(monkeypatch):
    vacio = LoteInteracciones(origen_comunidad="x", periodo_referencia="p", interacciones=[])
    monkeypatch.setattr(n8n.httpx, "post", lambda *a, **k: pytest.fail("no debe llamar a n8n"))
    assert n8n.enviar_lote_a_n8n(vacio)["status"] == "error"


def test_resultado_desde_paquete_sirve_para_la_revision_del_panel(paquete):
    resultado = n8n.resultado_desde_paquete(paquete, "2026-10-24")
    assert resultado["lote"].periodo_referencia == "2026-10-24"
    assert resultado["paquete_final"] is paquete
    assert resultado["analisis"] == []
    assert resultado["storage_resultado"] == {"status": "sin_datos"}


def test_el_analisis_por_interaccion_viaja_en_el_paquete_hasta_el_panel(paquete):
    paquete.analisis_por_interaccion = [
        AnalisisInteraccion(
            id="a1", autor="Ana", canal="#logros", tipo="otro", texto="Consegui mi primer empleo",
            sentimiento="Positivo", temas=["empleo"],
            puntuacion_relevancia=PuntuacionRelevancia(
                evidencia_explicita=2, utilidad_comunitaria=1, claridad_contexto=2),
            motivo_seleccion="Testimonio claro con evidencia explicita",
            categoria_accion="caso_exito",
        )
    ]
    # Igual que cuando el paquete pasa por n8n o Blob Storage: se serializa y se vuelve a leer.
    recibido = PaqueteDistribucion.model_validate_json(paquete.model_dump_json())

    resultado = n8n.resultado_desde_paquete(recibido, "2026-10-24")

    assert [a.id for a in resultado["analisis"]] == ["a1"]
    assert resultado["analisis"][0].categoria_accion == "caso_exito"


class _ClienteContenedorFalso:
    def __init__(self, blobs, contenidos=None):
        self._blobs = blobs
        self._contenidos = contenidos or {}

    def get_container_client(self, nombre):
        return self

    def list_blobs(self, name_starts_with=""):
        return [b for b in self._blobs if b.name.startswith(name_starts_with)]

    def get_blob_client(self, ruta):
        contenido = self._contenidos[ruta]
        return SimpleNamespace(download_blob=lambda: SimpleNamespace(readall=lambda: contenido.encode("utf-8")))


def _blob(nombre, minuto):
    return SimpleNamespace(name=nombre, last_modified=datetime(2026, 10, 24, 10, minuto, tzinfo=timezone.utc))


def test_listar_borradores_marca_pendientes_y_decididos(monkeypatch):
    blobs = [
        _blob("activos/2026-10-24-2026-10-20/paquete-distribucion-borrador.json", 1),
        _blob("activos/2026-10-24-2026-10-20/paquete-distribucion-aprobado.json", 5),
        _blob("activos/2026-10-24-2026-10-22/paquete-distribucion-borrador.json", 9),
        _blob("activos/2026-10-23-sin-borrador/paquete-distribucion-aprobado.json", 3),
        _blob("otra-carpeta/archivo.json", 2),
    ]
    monkeypatch.setattr(azure_storage, "obtener_blob_service_client", lambda: _ClienteContenedorFalso(blobs))

    lista, error = azure_storage.listar_borradores()

    assert error is None
    assert [b["periodo"] for b in lista] == ["2026-10-22", "2026-10-20"]
    assert [b["estado"] for b in lista] == ["pendiente", "aprobado"]


def test_listar_borradores_con_fallo_de_azure_devuelve_error(monkeypatch):
    def falla():
        raise RuntimeError("sin permisos")

    monkeypatch.setattr(azure_storage, "obtener_blob_service_client", falla)
    lista, error = azure_storage.listar_borradores()
    assert lista == [] and "sin permisos" in error


def test_leer_paquete_de_storage_reconstruye_el_modelo(paquete, monkeypatch):
    ruta = "activos/2026-10-24-2026-10-24/paquete-distribucion-borrador.json"
    cliente = _ClienteContenedorFalso([], {ruta: paquete.model_dump_json()})
    monkeypatch.setattr(azure_storage, "obtener_blob_service_client", lambda: cliente)

    leido = azure_storage.leer_paquete_de_storage(ruta)

    assert leido.activos_distribucion_generados.post_linkedin.titulo == "Primer empleo gracias a la comunidad"
