"""
Punto de entrada para LangSmith Studio (`langgraph dev`, ver langgraph.json).

Expone el grafo compilado con el nodo extra `cargar_lote`: en Studio la entrada es JSON simple
(`{"archivo": "data/interacciones_ejemplo.json"}`) y no objetos Pydantic.
"""
from src.graph.build_graph import construir_grafo

grafo = construir_grafo(para_studio=True)
