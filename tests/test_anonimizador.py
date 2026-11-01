from langsmith.anonymizer import create_anonymizer

from src.config import observabilidad


def test_enmascara_correos_y_telefonos():
    texto = "Escribeme a ana.perez@correo.com o llama al 612 345 678 / +34 612-345-6789."
    r = observabilidad.anonimizar_texto(texto)
    assert "ana.perez@correo.com" not in r and "612 345 678" not in r and "612-345-6789" not in r
    assert "[correo]" in r and "[telefono]" in r


def test_no_toca_fechas_ni_ids_ni_texto_normal():
    for texto in ("2026-10-02T09:00:00Z", "msg_001_ab12cd34", "Logre un 91 % de precision en 2026", "Semana_04_2026"):
        assert observabilidad.anonimizar_texto(texto) == texto


def test_autor_pasa_a_seudonimo_estable():
    a = observabilidad.anonimizar_texto("Sofia_R", ["lote", "interacciones", 0, "autor"])
    b = observabilidad.anonimizar_texto("Sofia_R", ["autor"])
    c = observabilidad.anonimizar_texto("Carlos_M", ["authorName"])
    assert a == b and a.startswith("autor-") and "Sofia" not in a
    assert c != a


def test_linea_autor_del_prompt_pasa_a_seudonimo():
    entrada = "Autor: Laura Gomez\nTestimonio: escribeme a a@b.co\n\nCONTEXTO"
    r = observabilidad.anonimizar_texto(entrada)
    assert "Laura" not in r and "[correo]" in r and "Testimonio:" in r and "CONTEXTO" in r
    assert r.splitlines()[0] == "Autor: " + observabilidad._seudonimo("Laura Gomez")


def test_nombre_del_autor_se_enmascara_tambien_en_el_texto_generado(monkeypatch):
    monkeypatch.setattr(observabilidad, "_nombres", {})
    monkeypatch.setattr(observabilidad, "_patron_nombres", None)
    observabilidad.registrar_autores(["Mario Ruiz", "Anonimo", "ab"])
    r = observabilidad.anonimizar_texto("¡Felicitaciones, Mario Ruiz! Gracias Mario, y a MARIO tambien. Marioneta no.")
    assert "Mario" not in r.replace("Marioneta", "") and "MARIO" not in r
    assert r.count(observabilidad._seudonimo("Mario Ruiz")) == 3 and "Marioneta" in r
    assert "Anonimo" not in observabilidad._nombres and "ab" not in observabilidad._nombres


def test_anonimizador_sobre_estructura_anidada():
    anonimizar = create_anonymizer(observabilidad.anonimizar_texto)
    datos = {"lote": {"interacciones": [{"autor": "Sofia_R", "texto": "mi correo es a@b.co"}]}, "n": 3}
    r = anonimizar(datos)
    inter = r["lote"]["interacciones"][0]
    assert inter["autor"].startswith("autor-") and inter["texto"] == "mi correo es [correo]" and r["n"] == 3


def test_config_traza_incluye_tags_y_metadata(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nebius")
    cfg = observabilidad.config_traza("panel", "Semana_04_2026", run_id="abc", origen=None)
    assert "canal:panel" in cfg["tags"]
    assert cfg["metadata"]["periodo_referencia"] == "Semana_04_2026"
    assert cfg["metadata"]["llm_provider"] == "nebius" and "prompt_version" in cfg["metadata"]
    assert "origen" not in cfg["metadata"] and cfg["run_id"] == "abc"


def test_anonimizado_se_puede_apagar(monkeypatch):
    monkeypatch.setenv("LANGSMITH_ANONIMIZAR", "false")
    assert observabilidad.anonimizado_activo() is False
    monkeypatch.delenv("LANGSMITH_ANONIMIZAR")
    assert observabilidad.anonimizado_activo() is True
