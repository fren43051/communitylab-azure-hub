"""Pruebas de la logica de calificacion del evaluador de prompts (sin llamar a ningun LLM)."""
import importlib.util
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _cargar_evaluador():
    spec = importlib.util.spec_from_file_location("evaluar_prompts", RAIZ / "scripts" / "evaluar_prompts.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


ev = _cargar_evaluador()


def _caso(id_, enrutamiento, sentimiento="Neutro", soporte=False):
    return {
        "input": {"id": id_},
        "expected_enrutamiento": enrutamiento,
        "expected_sentimiento": sentimiento,
        "expected_requiere_soporte": soporte,
    }


def test_acierto_exacto_cuenta_en_ambas_metricas():
    c = ev.calificar(_caso("val_001", "Logro", "Positivo"),
                     {"categoria_accion": "caso_exito", "sentimiento": "Positivo", "requiere_soporte": False})
    assert c == {"ok_categoria": True, "ok_categoria_ajustada": True, "ok_sentimiento": True, "ok_soporte": True}


def test_descartar_en_caso_discutible_solo_cuenta_en_la_ajustada():
    c = ev.calificar(_caso("val_044", "Duda"),
                     {"categoria_accion": "descartar", "sentimiento": "Neutral", "requiere_soporte": False})
    assert c["ok_categoria"] is False
    assert c["ok_categoria_ajustada"] is True


def test_descartar_en_caso_normal_sigue_siendo_error():
    c = ev.calificar(_caso("val_030", "Duda"),
                     {"categoria_accion": "descartar", "sentimiento": "Neutral", "requiere_soporte": False})
    assert c["ok_categoria"] is False
    assert c["ok_categoria_ajustada"] is False


def test_otra_categoria_en_caso_discutible_no_se_perdona():
    c = ev.calificar(_caso("val_015", "Logro", "Positivo"),
                     {"categoria_accion": "alerta_soporte", "sentimiento": "Neutral", "requiere_soporte": True})
    assert c["ok_categoria_ajustada"] is False


def test_la_escala_de_sentimiento_distingue_muy_positivo():
    caso = _caso("val_002", "Logro", "Altamente Positivo")
    assert ev.calificar(caso, {"categoria_accion": "caso_exito", "sentimiento": "Muy Positivo"})["ok_sentimiento"]
    assert not ev.calificar(caso, {"categoria_accion": "caso_exito", "sentimiento": "Positivo"})["ok_sentimiento"]


def test_los_casos_discutibles_existen_en_el_dataset_y_no_son_de_dificultad():
    datos = json.loads((RAIZ / "data" / "validation_ground_truth.json").read_text(encoding="utf-8"))
    por_id = {d["input"]["id"]: d for d in datos}
    assert len(ev.DESCARTE_ACEPTABLE) == 13
    for id_ in ev.DESCARTE_ACEPTABLE:
        assert id_ in por_id
        assert por_id[id_]["expected_enrutamiento"] in {"Duda", "Logro"}
        assert por_id[id_]["expected_apto_para_publicacion"] is False


def test_prompt_de_analisis_define_la_escala_de_sentimiento():
    from src.prompts.canal_prompts import PROMPT_ANALISIS, PROMPT_VERSION

    assert PROMPT_VERSION == "2.2"
    assert '"Muy Positivo": logro CONCLUIDO' in PROMPT_ANALISIS
    assert '"Neutral": preguntas, saludos' in PROMPT_ANALISIS
