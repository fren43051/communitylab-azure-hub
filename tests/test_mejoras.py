"""
Pruebas de las mejoras de robustez: adaptador de payload plano, puntaje determinista,
logs sin datos sensibles, idempotencia del webhook y dataset de validacion.
"""
import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import webhooks
from api.main import app
from src.config.logging_utils import FormatoJSON, sanitizar
from src.ingestion.adaptador import adaptar_payload, hash_payload, normalizar_entrada
from src.graph import nodes as nodos_grafo
from src.ingestion.models import (
    ActivosDistribucion, AnalisisInteraccion, LoteInteraccionesCrudo, PaqueteDistribucion,
    PuntuacionRelevancia, ResumenComunidad,
)
from src.ingestion.validador import validar_lote_crudo
from src.prompts.canal_prompts import PROMPT_ANALISIS, REGLAS_SEGURIDAD
from src.storage import azure_db
from src.storage.azure_db import persistir_en_db as _persistir_real
from tests.conftest import SECRETO_WEBHOOK_DE_PRUEBA

RAIZ = Path(__file__).resolve().parent.parent

PAYLOAD_PLANO = {
    "origen_comunidad": "Discord_Grupo_ONE_G10",
    "periodo_referencia": "Semana_04",
    "interacciones": [
        {"autor": "Mariana", "canal": "#logros", "tipo": "testimonio",
         "texto": "Quede seleccionada como desarrolladora junior de IA gracias a mi portfolio."},
        {"autor": "Lucas", "canal": "#dudas", "tipo": "pregunta_tecnica",
         "texto": "Como estructuro nodos condicionales en LangGraph con reintentos?"},
        {"autor": "Roto", "canal": "#soporte", "tipo": "tipo_inexistente", "texto": "   "},
    ],
}


# ---------------------------------------------------------------- adaptador
def test_adaptador_completa_ids_metadatos_y_tipos():
    adaptado = adaptar_payload(PAYLOAD_PLANO)
    assert adaptado["request_id"].startswith("req_")
    ids = [i["id"] for i in adaptado["interacciones"]]
    assert [i.rsplit("_", 1)[0] for i in ids] == ["msg_001", "msg_002", "msg_003"]
    assert adaptado["interacciones"][0]["metadata_origen"]["plataforma"] == "Discord"
    assert adaptado["interacciones"][2]["tipo"] == "otro"
    assert "id" not in PAYLOAD_PLANO["interacciones"][0]  # no muta la entrada


def test_payload_plano_se_valida_y_aisla_el_registro_corrupto():
    lote = LoteInteraccionesCrudo.model_validate(adaptar_payload(PAYLOAD_PLANO))
    validos, rechazados = validar_lote_crudo(lote)
    assert len(validos.interacciones) == 2
    assert [r["id"].rsplit("_", 1)[0] for r in rechazados] == ["msg_003"]


def test_adaptador_respeta_ids_y_request_id_existentes():
    payload = {**PAYLOAD_PLANO, "request_id": "req_abc"}
    payload["interacciones"] = [{**PAYLOAD_PLANO["interacciones"][0], "id": "mi-id"}]
    adaptado = adaptar_payload(payload)
    assert adaptado["request_id"] == "req_abc"
    assert adaptado["interacciones"][0]["id"] == "mi-id"


def test_ids_autogenerados_son_estables_en_reintentos():
    ids_1 = [i["id"] for i in adaptar_payload(PAYLOAD_PLANO)["interacciones"]]
    ids_2 = [i["id"] for i in adaptar_payload(PAYLOAD_PLANO)["interacciones"]]
    assert ids_1 == ids_2
    assert len(set(ids_1)) == len(ids_1)


def test_ids_autogenerados_no_colisionan_entre_lotes_distintos():
    otro = {**PAYLOAD_PLANO, "periodo_referencia": "Semana_05", "interacciones": [
        {**PAYLOAD_PLANO["interacciones"][1], "texto": "Otra pregunta distinta sobre LangGraph y memoria."},
    ]}
    ids_a = {i["id"] for i in adaptar_payload(PAYLOAD_PLANO)["interacciones"]}
    ids_b = {i["id"] for i in adaptar_payload(otro)["interacciones"]}
    assert ids_a.isdisjoint(ids_b)


def test_ids_autogenerados_usan_el_request_id_del_emisor_si_existe():
    a = adaptar_payload({**PAYLOAD_PLANO, "request_id": "req_1"})["interacciones"][0]["id"]
    b = adaptar_payload({**PAYLOAD_PLANO, "request_id": "req_2"})["interacciones"][0]["id"]
    assert a != b
    assert a == adaptar_payload({**PAYLOAD_PLANO, "request_id": "req_1"})["interacciones"][0]["id"]


def test_hash_payload_es_estable_ante_el_orden_de_claves():
    assert hash_payload({"a": 1, "b": [1, 2]}) == hash_payload({"b": [1, 2], "a": 1})
    assert hash_payload({"a": 1}) != hash_payload({"a": 2})


def test_hash_payload_ignora_el_orden_de_las_interacciones_pero_no_su_contenido():
    a = {"id": "1", "texto": "hola"}
    b = {"id": "2", "texto": "adios"}
    assert hash_payload({"interacciones": [a, b]}) == hash_payload({"interacciones": [b, a]})
    assert hash_payload({"interacciones": [a, b]}) != hash_payload({"interacciones": [a]})
    assert hash_payload({"interacciones": [a, a]}) != hash_payload({"interacciones": [a]})
    assert hash_payload({"x": [1, 2]}) != hash_payload({"x": [2, 1]})


# ---------------------------------------------------------------- puntaje
def test_total_de_puntuacion_se_calcula_en_codigo():
    p = PuntuacionRelevancia(evidencia_explicita=2, utilidad_comunitaria=1, claridad_contexto=1)
    assert p.total == 4
    # un total incorrecto devuelto por el LLM se ignora, no rompe la validacion
    p2 = PuntuacionRelevancia(evidencia_explicita=1, utilidad_comunitaria=1, claridad_contexto=1, total=99)
    assert p2.total == 3


def test_prompt_de_analisis_incluye_reglas_de_seguridad_y_no_pide_total():
    assert REGLAS_SEGURIDAD in PROMPT_ANALISIS
    assert "NO incluyas \"total\"" in PROMPT_ANALISIS


# ---------------------------------------------------------------- logs
def test_sanitizar_redacta_pii_y_credenciales():
    texto = "Escribeme a ana@correo.com o al +57 300 123 4567 AccountKey=abc123XYZ"
    limpio = sanitizar(texto)
    assert "ana@correo.com" not in limpio
    assert "300 123 4567" not in limpio
    assert "abc123XYZ" not in limpio


def test_sanitizar_oculta_claves_sensibles_en_dicts():
    assert sanitizar({"webhook_secret": "x", "ok": "dato"}) == {"webhook_secret": "[REDACTED]", "ok": "dato"}


def test_formato_json_emite_json_valido_y_sanitizado():
    registro = logging.LogRecord("t", logging.INFO, __file__, 1, "contacto ana@correo.com", None, None)
    registro.datos = {"password": "p", "n": 2}
    salida = json.loads(FormatoJSON().format(registro))
    assert "ana@correo.com" not in salida["mensaje"]
    assert salida["password"] == "[REDACTED]" and salida["n"] == 2


# ---------------------------------------------------------------- webhook
@pytest.fixture(autouse=True)
def _sin_blob(monkeypatch):
    """Blob Storage simulado; la base de datos NO se simula (SQLite temporal del conftest)."""
    monkeypatch.setattr(
        nodos_grafo, "subir_paquete_a_storage",
        lambda paquete, periodo_referencia, sufijo: {
            "status": "guardado_con_exito", "contenedor": "activos-marketing", "ruta_objeto": "prueba/borrador.json",
        },
    )


class _GrafoFalso:
    """Sustituye solo al LLM: el guardado usa el nodo real `nodo_guardar_storage` (persistencia incluida)."""
    llamadas = 0

    def invoke(self, estado, config=None):
        _GrafoFalso.llamadas += 1
        analisis = [
            AnalisisInteraccion(
                id=i.id, autor=i.autor, canal=i.canal, tipo="feedback", texto=i.texto,
                sentimiento="Positivo", temas=["x"],
                puntuacion_relevancia=PuntuacionRelevancia(
                    evidencia_explicita=2, utilidad_comunitaria=1, claridad_contexto=1),
                motivo_seleccion="Comentario util para la comunidad", categoria_accion="faq_tip",
            )
            for i in estado["lote"].interacciones
        ]
        paquete = PaqueteDistribucion(
            status="exito",
            resumen_comunidad=ResumenComunidad(
                total_interacciones_procesadas=len(analisis), registros_validos=len(analisis),
                sentimiento_predominante="Neutral", temas_principales=["x"],
            ),
            analisis_por_interaccion=analisis,
            activos_distribucion_generados=ActivosDistribucion(),
        )
        guardado = nodos_grafo.nodo_guardar_storage({**estado, "paquete_final": paquete})
        return {"paquete_final": guardado["paquete_final"], "db_resultado": guardado["db_resultado"]}


def test_webhook_acepta_payload_plano_y_responde_duplicado_sin_reprocesar(monkeypatch):
    monkeypatch.setattr(webhooks, "GRAFO", _GrafoFalso())
    webhooks._RESPUESTAS.clear()
    _GrafoFalso.llamadas = 0
    client = TestClient(app)
    cabeceras = {"X-Webhook-Secret": SECRETO_WEBHOOK_DE_PRUEBA}

    r1 = client.post("/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers=cabeceras)
    assert r1.status_code == 200, r1.text
    assert r1.json()["duplicado"] is False
    assert r1.json()["registros_rechazados"] == 1

    r2 = client.post("/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers=cabeceras)
    assert r2.status_code == 200
    assert r2.json()["duplicado"] is True
    assert r2.json()["huella"] == r1.json()["huella"]
    assert _GrafoFalso.llamadas == 1


def test_idempotencia_compartida_entre_replicas_via_base_de_datos(monkeypatch):
    """Otra replica (memoria vacia) detecta el duplicado porque la respuesta esta en la base."""
    monkeypatch.setattr(webhooks, "GRAFO", _GrafoFalso())
    webhooks._RESPUESTAS.clear()
    _GrafoFalso.llamadas = 0
    client = TestClient(app)
    cabeceras = {"X-Webhook-Secret": SECRETO_WEBHOOK_DE_PRUEBA}

    r1 = client.post("/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers=cabeceras)
    assert r1.json()["duplicado"] is False

    webhooks._RESPUESTAS.clear()  # simula una replica nueva o un reinicio
    r2 = client.post("/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers=cabeceras)
    assert r2.status_code == 200
    assert r2.json()["duplicado"] is True
    assert r2.json()["huella"] == r1.json()["huella"]
    assert _GrafoFalso.llamadas == 1


def test_webhook_deja_filas_en_la_base_de_datos(monkeypatch):
    """Asercion post-ejecucion: tras un lote real las tablas tienen las filas esperadas (no solo 'existen')."""
    monkeypatch.setattr(webhooks, "GRAFO", _GrafoFalso())
    webhooks._RESPUESTAS.clear()
    antes = azure_db.consultar_estadisticas_db()
    assert (antes["total_interacciones_guardadas"], antes["total_paquetes_guardados"]) == (0, 0)

    r = TestClient(app).post(
        "/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers={"X-Webhook-Secret": SECRETO_WEBHOOK_DE_PRUEBA},
    )
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["persistencia_ok"] is True
    assert cuerpo["base_de_datos"]["status"] == "guardado_en_db"

    despues = azure_db.consultar_estadisticas_db()
    validas = cuerpo["registros_recibidos"] - cuerpo["registros_rechazados"]
    assert validas == 2
    assert despues["total_interacciones_guardadas"] == validas
    assert despues["total_paquetes_guardados"] == 1
    assert despues["ultimos_paquetes"][0]["estado"] == "pendiente"


def test_webhook_avisa_y_no_cachea_si_no_se_pudo_persistir(monkeypatch):
    """Si la base falla, la respuesta lo dice y el reintento vuelve a procesar y a guardar (no es 'duplicado')."""
    monkeypatch.setattr(webhooks, "GRAFO", _GrafoFalso())
    webhooks._RESPUESTAS.clear()
    _GrafoFalso.llamadas = 0
    cliente = TestClient(app)
    cabeceras = {"X-Webhook-Secret": SECRETO_WEBHOOK_DE_PRUEBA}

    monkeypatch.setattr(
        nodos_grafo, "persistir_en_db",
        lambda *a, **k: {"status": "error_db", "detalle_error": "base caida"},
    )
    r1 = cliente.post("/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers=cabeceras)
    assert r1.status_code == 200
    assert r1.json()["persistencia_ok"] is False
    assert azure_db.consultar_estadisticas_db()["total_paquetes_guardados"] == 0

    monkeypatch.setattr(nodos_grafo, "persistir_en_db", _persistir_real)  # la base se recupera
    r2 = cliente.post("/api/webhooks/linkedin", json=PAYLOAD_PLANO, headers=cabeceras)
    assert r2.json()["duplicado"] is False
    assert r2.json()["persistencia_ok"] is True
    assert _GrafoFalso.llamadas == 2
    stats = azure_db.consultar_estadisticas_db()
    assert (stats["total_interacciones_guardadas"], stats["total_paquetes_guardados"]) == (2, 1)


def test_idempotencia_expira_y_no_lanza_si_la_base_falla(monkeypatch):

    assert azure_db.guardar_respuesta_idempotente("h1", {"a": 1}) is True
    assert azure_db.buscar_respuesta_idempotente("h1") == {"a": 1}
    assert azure_db.buscar_respuesta_idempotente("otra") is None

    monkeypatch.setattr(azure_db, "TTL_IDEMPOTENCIA_SEGUNDOS", -10)
    assert azure_db.buscar_respuesta_idempotente("h1") is None

    def romper():
        raise RuntimeError("base caida")

    monkeypatch.setattr(azure_db, "obtener_conexion_db", romper)
    assert azure_db.guardar_respuesta_idempotente("h2", {}) is False
    assert azure_db.buscar_respuesta_idempotente("h2") is None


# ---------------------------------------------------------------- dataset
def test_dataset_de_validacion_tiene_cuotas_esperadas():
    datos = json.loads((RAIZ / "data" / "validation_ground_truth.json").read_text(encoding="utf-8"))
    assert len(datos) == 75
    assert len({d["input"]["id"] for d in datos}) == 75
    cuentas = {}
    for d in datos:
        cuentas[d["expected_enrutamiento"]] = cuentas.get(d["expected_enrutamiento"], 0) + 1
    assert cuentas == {"Logro": 24, "Duda": 26, "Dificultad": 25}


def test_dataset_de_validacion_se_carga_completo_como_lote():
    """El JSON de 75 casos etiquetados (lista con `input`) entra entero, sin envolverlo a mano."""
    datos = json.loads((RAIZ / "data" / "validation_ground_truth.json").read_text(encoding="utf-8"))
    lote = LoteInteraccionesCrudo.model_validate(adaptar_payload(normalizar_entrada(datos)))
    validos, rechazados = validar_lote_crudo(lote)
    assert len(validos.interacciones) == 75
    assert rechazados == []
    assert validos.origen_comunidad == "Discord"
    assert validos.periodo_referencia == "2026-09-21"
    assert {i.tipo for i in validos.interacciones} == {"otro"}


def test_lote_en_formato_linkedin_se_valida_y_se_puede_enviar_a_n8n():
    """Eventos {id, authorName, comment, createdAt} (formato del lote de n8n) no deben quedar vacios."""
    from src.integraciones.n8n import lote_a_eventos

    eventos = [
        {"id": "prueba-001", "authorName": "Camila", "comment": "Consegui mi primer trabajo gracias a la comunidad.",
         "createdAt": "2026-10-24T08:00:00Z"},
        {"id": "prueba-002", "authorName": "Diego", "comment": "Como conecto LangGraph con identidad administrada?",
         "createdAt": "2026-10-24T08:05:00Z"},
    ]
    lote = LoteInteraccionesCrudo.model_validate(adaptar_payload(normalizar_entrada(eventos)))
    validos, rechazados = validar_lote_crudo(lote)
    assert len(validos.interacciones) == 2
    assert rechazados == []
    assert validos.origen_comunidad == "linkedin"
    assert validos.periodo_referencia == "2026-10-24"
    assert validos.interacciones[0].autor == "Camila"
    assert [e["comment"] for e in lote_a_eventos(validos)] == [e["comment"] for e in eventos]


def test_normalizar_entrada_acepta_lista_de_interacciones_y_rechaza_otros_tipos():
    lista = [{"autor": "Ana", "canal": "#x", "texto": "Hola comunidad"}]
    assert normalizar_entrada(lista)["interacciones"] == lista
    assert normalizar_entrada(PAYLOAD_PLANO) is PAYLOAD_PLANO
    with pytest.raises(ValueError):
        normalizar_entrada("texto suelto")
