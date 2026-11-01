"""Construcción del grafo LangGraph para CommunityLab en Azure."""
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START, END
from src.config.observabilidad import configurar_langsmith
from src.graph.state import CommunityLabState
from src.graph.nodes import (
    nodo_analizar, nodo_generar_caso_exito, nodo_generar_faq,
    nodo_consolidar, nodo_guardar_storage, enrutar_categorias,
)


ARCHIVO_POR_DEFECTO = "data/interacciones_ejemplo.json"


class EntradaStudio(TypedDict, total=False):
    """Entrada del grafo en LangSmith Studio: basta la ruta de un JSON de interacciones."""
    archivo: str


def nodo_cargar_lote(state: dict) -> dict:
    """Solo para Studio: convierte el JSON de entrada en el estado inicial (lote validado y rechazados)."""
    from src.ingestion.loader import cargar_json

    lote, rechazados = cargar_json(state.get("archivo") or ARCHIVO_POR_DEFECTO)
    return {
        "lote": lote,
        "rechazados": rechazados,
        "analisis": [],
        "paquete_final": None,
        "storage_resultado": None,
    }


def construir_grafo(para_studio: bool = False):
    """Con para_studio=True se anade el nodo `cargar_lote` y la entrada es solo `{"archivo": ruta}`."""
    configurar_langsmith()
    grafo = StateGraph(CommunityLabState, input_schema=EntradaStudio) if para_studio else StateGraph(CommunityLabState)
    if para_studio:
        grafo.add_node("cargar_lote", nodo_cargar_lote)
    grafo.add_node("analizar", nodo_analizar)
    grafo.add_node("generar_caso_exito", nodo_generar_caso_exito)
    grafo.add_node("generar_faq", nodo_generar_faq)
    grafo.add_node("consolidar", nodo_consolidar)
    grafo.add_node("guardar_storage", nodo_guardar_storage)

    if para_studio:
        grafo.add_edge(START, "cargar_lote")
        grafo.add_edge("cargar_lote", "analizar")
    else:
        grafo.add_edge(START, "analizar")
    grafo.add_conditional_edges("analizar", enrutar_categorias, {
        "generar_caso_exito": "generar_caso_exito",
        "generar_faq": "generar_faq",
        "consolidar": "consolidar",
    })
    grafo.add_edge("generar_caso_exito", "consolidar")
    grafo.add_edge("generar_faq", "consolidar")
    grafo.add_edge("consolidar", "guardar_storage")
    grafo.add_edge("guardar_storage", END)
    return grafo.compile(name="CommunityLab")
