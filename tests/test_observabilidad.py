import os

import pytest

from src.config import observabilidad


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    for nombre in ("LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT"):
        monkeypatch.delenv(nombre, raising=False)


def test_apagado_por_defecto(monkeypatch):
    monkeypatch.setattr(observabilidad, "obtener_secreto", lambda nombre: "clave")
    assert observabilidad.configurar_langsmith() is False
    assert "LANGSMITH_API_KEY" not in os.environ


def test_activo_con_clave_y_proyecto_por_defecto(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(observabilidad, "obtener_secreto", lambda nombre: "clave-prueba")
    assert observabilidad.configurar_langsmith() is True
    assert os.environ["LANGSMITH_API_KEY"] == "clave-prueba"
    assert os.environ["LANGSMITH_PROJECT"] == observabilidad.PROYECTO_POR_DEFECTO


def test_sin_clave_se_desactiva(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(observabilidad, "obtener_secreto", lambda nombre: None)
    assert observabilidad.configurar_langsmith() is False
    assert os.environ["LANGSMITH_TRACING"] == "false"


def test_error_del_vault_no_rompe_el_grafo(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")

    def falla(nombre):
        raise RuntimeError("vault caido")

    monkeypatch.setattr(observabilidad, "obtener_secreto", falla)
    assert observabilidad.configurar_langsmith() is False
