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
from src.ingestion.models import (
    ActivosDistribucion, LoteInteraccionesCrudo, PaqueteDistribucion, PuntuacionRelevancia,
    ResumenComunidad,
)
from src.ingestion.validador import validar_lote_crudo
from src.prompts.canal_prompts import PROMPT_ANALISIS, REGLAS_SEGURIDAD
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
    assert ids == ["msg_001", "msg_002", "msg_003"]
    assert adaptado["interacciones"][0]["metadata_origen"]["plataforma"] == "Discord"
    assert adaptado["interacciones"][2]["tipo"] == "otro"
    assert "id" not in PAYLOAD_PLANO["interacciones"][0]  # no muta la entrada


def test_payload_plano_se_valida_y_aisla_el_registro_corrupto():
    lote = LoteInteraccionesCrudo.model_validate(adaptar_payload(PAYLOAD_PLANO))
    validos, rechazados = validar_lote_crudo(lote)
    assert len(validos.interacciones) == 2
    assert [r["id"] for r in rechazados] == ["msg_003"]


def test_adaptador_respeta_ids_y_request_id_existentes():
    payload = {**PAYLOAD_PLANO, "request_id": "req_abc"}
    payload["interacciones"] = [{**PAYLOAD_PLANO["interacciones"][0], "id": "mi-id"}]
    adaptado = adaptar_payload(payload)
    assert adaptado["request_id"] == "req_abc"
    assert adaptado["interacciones"][0]["id"] == "mi-id"


def test_hash_payload_es_estable_ante_el_orden_de_claves():
    assert hash_payload({"a": 1, "b": [1, 2]}) == hash_payload({"b": [1, 2], "a": 1})
    assert hash_payload({"a": 1}) != hash_payload({"a": 2})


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
class _GrafoFalso:
    llamadas = 0

    def invoke(self, estado):
        _GrafoFalso.llamadas += 1
        paquete = PaqueteDistribucion(
            status="exito",
            resumen_comunidad=ResumenComunidad(
                total_interacciones_procesadas=2, registros_validos=2, sentimiento_predominante="Neutral",
                temas_principales=["x"],
            ),
            activos_distribucion_generados=ActivosDistribucion(),
        )
        return {"paquete_final": paquete}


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


def test_idempotencia_expira_y_no_lanza_si_la_base_falla(monkeypatch):
    from src.storage import azure_db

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
