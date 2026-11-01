import importlib.util
from pathlib import Path

import pytest

_RUTA = Path(__file__).resolve().parent.parent / "scripts" / "langsmith_juez.py"
_spec = importlib.util.spec_from_file_location("langsmith_juez", _RUTA)
juez = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(juez)


def test_muestrear_respeta_la_tasa_y_es_reproducible():
    runs = list(range(50))
    a = juez.muestrear(runs, 0.1, semilla=1)
    assert len(a) == 5 and a == juez.muestrear(runs, 0.1, semilla=1)


def test_muestrear_toma_al_menos_una_y_maneja_vacios():
    assert len(juez.muestrear([1, 2, 3], 0.1, semilla=1)) == 1
    assert juez.muestrear([], 0.5) == [] and juez.muestrear([1, 2], 0) == []


def test_extraer_textos_de_una_traza_del_grafo():
    entradas = {"lote": {"interacciones": [{"texto": "Consegui empleo"}, {"texto": "Gracias"}]}}
    salidas = {"activos_generados": [{"post_linkedin": {"cuerpo": "Felicidades"}}]}
    originales, generado = juez.extraer_textos(entradas, salidas)
    assert "- Consegui empleo" in originales and "Felicidades" in generado
    assert juez.extraer_textos({}, {"activos_generados": []}) == ("", "")


def test_calificar_convierte_la_respuesta_en_feedback():
    r = juez.calificar({"fidelidad": 1, "sin_invenciones": 0, "tono": 1, "motivo": "inventa una cifra"})
    assert r["juez_fidelidad"][0] == 1 and r["juez_sin_invenciones"] == (0, "inventa una cifra")


def test_calificar_rechaza_formatos_invalidos():
    with pytest.raises(ValueError):
        juez.calificar({"fidelidad": 7, "sin_invenciones": 1, "tono": 1})
    with pytest.raises(KeyError):
        juez.calificar({"fidelidad": 1})
