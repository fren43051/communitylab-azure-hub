"""Agente de Claude en Foundry para el panel: contexto, FAQ con respaldo y lote compartido con su base."""
from types import SimpleNamespace

from src.graph import foundry_agent, nodes
from src.ingestion.models import AnalisisInteraccion, PuntuacionRelevancia
from src.knowledge import base_conocimiento


def _analisis(id_, categoria, texto, evidencia=2, temas=None, autor="Ana Perez"):
    return AnalisisInteraccion(
        id=id_, autor=autor, canal="general", tipo="otro", texto=texto, sentimiento="Positivo",
        temas=temas if temas is not None else ["python"],
        puntuacion_relevancia=PuntuacionRelevancia(
            evidencia_explicita=evidencia, utilidad_comunitaria=1, claridad_contexto=1,
        ),
        motivo_seleccion="Motivo de prueba suficiente", categoria_accion=categoria,
    )


def test_el_agente_del_panel_es_el_de_claude_y_se_puede_cambiar(monkeypatch):
    monkeypatch.delenv("FOUNDRY_PANEL_AGENT_NAME", raising=False)
    assert foundry_agent.nombre_agente_panel() == "plucky-agent-xdnw3tr1qw"
    assert foundry_agent.nombre_agente_panel() != foundry_agent.AGENTE_POR_DEFECTO
    monkeypatch.setenv("FOUNDRY_PANEL_AGENT_NAME", "otro-agente")
    assert foundry_agent.nombre_agente_panel() == "otro-agente"


def test_mensaje_con_contexto_incluye_instrucciones_conocimiento_y_memoria(monkeypatch):
    monkeypatch.setattr(base_conocimiento, "buscar_conocimiento", lambda consulta, k=3: ["fragmento publicado"])
    from src.knowledge import memoria_agente
    monkeypatch.setattr(memoria_agente, "recuperar_memorias", lambda curador, consulta, max_items=4: ["tono cercano"])

    primero = foundry_agent.mensaje_con_contexto("hola", "ana", con_instrucciones=True)
    assert "INSTRUCCIONES DEL PROYECTO" in primero
    assert "fragmento publicado" in primero and "tono cercano" in primero
    assert primero.endswith("MENSAJE:\nhola")

    despues = foundry_agent.mensaje_con_contexto("hola", "ana", con_instrucciones=False)
    assert "INSTRUCCIONES DEL PROYECTO" not in despues
    assert "fragmento publicado" in despues


def test_mensaje_sin_contexto_se_envia_tal_cual(monkeypatch):
    monkeypatch.setattr(base_conocimiento, "buscar_conocimiento", lambda consulta, k=3: [])
    from src.knowledge import memoria_agente
    monkeypatch.setattr(memoria_agente, "recuperar_memorias", lambda curador, consulta, max_items=4: [])
    assert foundry_agent.mensaje_con_contexto("hola", "ana") == "hola"


def test_lote_compartido_omite_descartadas_fallidas_y_el_autor():
    analisis = [
        _analisis("a", "faq_tip", "¿Como instalo LangGraph?", evidencia=1),
        _analisis("b", "caso_exito", "Consegui empleo gracias al taller", evidencia=2),
        _analisis("c", "descartar", "spam spam"),
        _analisis("d", "faq_tip", "fallo", temas=["analisis_no_disponible"]),
    ]
    docs = base_conocimiento.analisis_a_documentos(analisis, "2026-10")
    assert [d["snippet_parent_id"].split("/")[-1] for d in docs] == ["b", "a"]  # mas relevante primero
    for d in docs:
        assert "NO publicada" in d["snippet"]
        assert "Ana Perez" not in d["snippet"]
        assert d["snippet_parent_id"].startswith("communitylab-lote/")
    # ids estables: compartir de nuevo el mismo lote no duplica fragmentos
    assert [d["uid"] for d in docs] == [d["uid"] for d in base_conocimiento.analisis_a_documentos(analisis, "2026-10")]


def test_lote_compartido_respeta_el_maximo():
    analisis = [_analisis(str(i), "faq_tip", f"duda {i}") for i in range(5)]
    assert len(base_conocimiento.analisis_a_documentos(analisis, "p", maximo=2)) == 2


def test_compartir_lote_indexa_y_nunca_lanza(monkeypatch):
    monkeypatch.setenv("KB_ENABLED", "true")
    analisis = [_analisis("a", "faq_tip", "¿Como instalo LangGraph?")]
    monkeypatch.setattr(base_conocimiento, "indexar_documentos",
                        lambda docs: {"status": "indexado", "documentos": len(docs), "ids": []})
    assert base_conocimiento.compartir_lote(analisis, "p")["documentos"] == 1

    def falla(_docs):
        raise RuntimeError("403 sin permisos")

    monkeypatch.setattr(base_conocimiento, "indexar_documentos", falla)
    resultado = base_conocimiento.compartir_lote(analisis, "p")
    assert resultado["status"] == "error" and "403" in resultado["detalle"]

    assert base_conocimiento.compartir_lote([], "p")["status"] == "omitido"


def test_compartir_lote_omitido_si_la_base_esta_desactivada(monkeypatch):
    monkeypatch.setenv("KB_ENABLED", "false")
    assert base_conocimiento.compartir_lote([_analisis("a", "faq_tip", "duda")], "p")["status"] == "omitido"


def _estado_faq():
    return {"analisis": [_analisis("a", "faq_tip", "¿Como instalo LangGraph en Windows?")], "curador": None}


def test_faq_la_redacta_el_agente_de_claude(monkeypatch):
    monkeypatch.setenv("FAQ_AGENTE", "true")
    monkeypatch.setattr(nodes, "_contexto_de_apoyo", lambda *_a: "")
    usados = []

    def llm_json(_prompt, _entrada, intentos=3, llm=None):
        usados.append(llm)
        return {"tema": "Instalar LangGraph", "origen": "Duda de Ana", "status": "respondida"}

    monkeypatch.setattr(nodes, "_llm_json", llm_json)
    activos = nodes.nodo_generar_faq(_estado_faq())["activos_generados"]
    assert activos[0]["sugerencia_contenido_faq"].tema == "Instalar LangGraph"
    assert len(usados) == 1 and usados[0].agent_name == foundry_agent.nombre_agente_panel()


def test_faq_vuelve_al_modelo_del_pipeline_si_el_agente_falla(monkeypatch):
    monkeypatch.setenv("FAQ_AGENTE", "true")
    monkeypatch.setattr(nodes, "_contexto_de_apoyo", lambda *_a: "")
    llamadas = []

    def llm_json(_prompt, _entrada, intentos=3, llm=None):
        llamadas.append(llm)
        if llm is not None:
            raise RuntimeError("agente no disponible")
        return {"tema": "Instalar LangGraph", "origen": "Duda de Ana", "status": "respondida"}

    monkeypatch.setattr(nodes, "_llm_json", llm_json)
    activos = nodes.nodo_generar_faq(_estado_faq())["activos_generados"]
    assert activos[0]["sugerencia_contenido_faq"].tema == "Instalar LangGraph"
    assert llamadas[0] is not None and llamadas[1] is None


def test_faq_con_agente_desactivado_usa_solo_el_modelo_del_pipeline(monkeypatch):
    monkeypatch.setenv("FAQ_AGENTE", "false")
    monkeypatch.setattr(nodes, "_contexto_de_apoyo", lambda *_a: "")
    llamadas = []

    def llm_json(_prompt, _entrada, intentos=3, llm=None):
        llamadas.append(llm)
        return {"tema": "T", "origen": "O", "status": "respondida"}

    monkeypatch.setattr(nodes, "_llm_json", llm_json)
    nodes.nodo_generar_faq(_estado_faq())
    assert llamadas == [None]
