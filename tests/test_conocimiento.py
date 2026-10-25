"""Pruebas de la base de conocimiento y la memoria del agente (sin red)."""
from src.graph import nodes
from src.ingestion.models import ActivosDistribucion, PaqueteDistribucion, PostLinkedIn, ResumenComunidad
from src.knowledge import base_conocimiento as kb
from src.knowledge import memoria_agente as mem
from src.graph.foundry_agent import limpiar_citas
from src.storage.revision import registrar_aprendizaje, titulo_del_paquete


def _paquete() -> PaqueteDistribucion:
    return PaqueteDistribucion(
        status="exito",
        resumen_comunidad=ResumenComunidad(
            total_interacciones_procesadas=1, registros_validos=1, registros_rechazados=0,
            sentimiento_predominante="Positivo", temas_principales=["azure"], alertas_soporte=[],
        ),
        activos_distribucion_generados=ActivosDistribucion(
            post_linkedin=PostLinkedIn(
                titulo="Gran logro", cuerpo="Cuerpo del post con mas de veinte caracteres",
                potencial_engagement="Alto", source_ids=["a"],
            ),
        ),
    )


def test_scope_curador_es_valido_para_foundry():
    assert mem.scope_curador("Nelson.Reyes") == "curador-nelson-reyes"
    assert mem.scope_curador("") == "curador-equipo"
    assert mem.scope_curador(None) == "curador-equipo"


def test_paquete_a_documentos_es_determinista():
    docs = kb.paquete_a_documentos(_paquete(), "2026-10", "ana", "buen tono")
    assert len(docs) == 1
    assert "Gran logro" in docs[0]["snippet"] and "buen tono" in docs[0]["snippet"]
    assert docs == kb.paquete_a_documentos(_paquete(), "2026-10", "ana", "buen tono")


def test_desactivadas_no_tocan_azure():
    assert kb.publicar_aprobado(_paquete(), "2026-10", "ana")["status"] == "omitido"
    assert kb.buscar_conocimiento("hola") == []
    assert mem.recordar_decision("ana", "aprobado", "t", None)["status"] == "omitido"
    assert mem.recuperar_memorias("ana", "hola") == []


def test_registrar_aprendizaje_solo_indexa_aprobados(monkeypatch):
    llamadas = []
    monkeypatch.setattr("src.storage.revision.publicar_aprobado", lambda *a: llamadas.append(a) or {"status": "indexado"})
    monkeypatch.setattr("src.storage.revision.recordar_decision", lambda *a: {"status": "guardado"})
    registrar_aprendizaje(_paquete(), "2026-10", "rechazado", "ana", "motivo")
    assert llamadas == []
    res = registrar_aprendizaje(_paquete(), "2026-10", "aprobado", "ana")
    assert len(llamadas) == 1 and res["base_conocimiento"]["status"] == "indexado"
    assert titulo_del_paquete(_paquete()) == "Gran logro"


def test_contexto_de_apoyo_incluye_kb_y_memoria(monkeypatch):
    monkeypatch.setattr(nodes, "buscar_conocimiento", lambda q, k=3: ["fragmento A"])
    monkeypatch.setattr(nodes, "recuperar_memorias", lambda c, q, max_items=4: ["prefiere tono cercano"])
    ctx = nodes._contexto_de_apoyo("duda", "ana")
    assert "fragmento A" in ctx and "prefiere tono cercano" in ctx
    monkeypatch.setattr(nodes, "buscar_conocimiento", lambda q, k=3: [])
    monkeypatch.setattr(nodes, "recuperar_memorias", lambda c, q, max_items=4: [])
    assert nodes._contexto_de_apoyo("duda", "ana") == ""


def test_limpiar_citas():
    assert limpiar_citas("Hola \u30107:0\u2020source\u3011 mundo") == "Hola  mundo"
