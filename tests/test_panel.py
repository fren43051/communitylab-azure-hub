"""
Pruebas del login y del panel Streamlit (AppTest, sin red ni LLM).
"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app import auth

RUTA_APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")
USUARIO = "curador-prueba"
CLAVE = "clave-de-prueba-12345"


@pytest.fixture(autouse=True)
def entorno_panel(monkeypatch):
    monkeypatch.setenv("PANEL_USER", USUARIO)
    monkeypatch.setenv("PANEL_PASSWORD", CLAVE)
    monkeypatch.delenv("PANEL_AUTH_DISABLED", raising=False)
    auth._fallos.clear()
    yield
    auth._fallos.clear()


def _app() -> AppTest:
    return AppTest.from_file(RUTA_APP, default_timeout=30).run()


def _enviar_login(at: AppTest, usuario: str, clave: str) -> AppTest:
    at.text_input[0].set_value(usuario)
    at.text_input[1].set_value(clave)
    at.button[0].click()
    return at.run()


def test_sin_sesion_solo_se_ve_el_login():
    at = _app()
    assert not at.exception
    assert "autenticado" not in at.session_state
    etiquetas = [b.label for b in at.button]
    assert "Entrar" in etiquetas
    assert "Cargar demo" not in etiquetas


def test_clave_incorrecta_se_rechaza():
    at = _enviar_login(_app(), USUARIO, "otra-clave")
    assert not at.exception
    assert any("incorrectos" in e.value for e in at.error)
    assert "Cargar demo" not in [b.label for b in at.button]


def test_credenciales_correctas_abren_el_panel_y_permiten_cargar_demo():
    at = _enviar_login(_app(), USUARIO, CLAVE)
    assert not at.exception
    assert at.session_state["autenticado"] is True
    etiquetas = [b.label for b in at.button]
    assert "Cargar demo" in etiquetas and "Cerrar sesión" in etiquetas

    cargar = next(b for b in at.button if b.label == "Cargar demo")
    cargar.click()
    at.run()
    assert not at.exception
    assert any("Procesar y generar activos" in b.label for b in at.button)


def test_panel_cerrado_si_no_hay_credenciales_configuradas(monkeypatch):
    monkeypatch.delenv("PANEL_USER", raising=False)
    monkeypatch.delenv("PANEL_PASSWORD", raising=False)
    at = _enviar_login(_app(), USUARIO, CLAVE)
    assert any("no esta configurado" in e.value for e in at.error)
    assert "Cargar demo" not in [b.label for b in at.button]


def test_bloqueo_tras_demasiados_intentos_fallidos():
    for _ in range(auth.MAX_INTENTOS):
        ok, _msg = auth.verificar(USUARIO, "mala")
        assert not ok
    ok, mensaje = auth.verificar(USUARIO, CLAVE)  # incluso con la clave buena
    assert not ok and "Demasiados intentos" in mensaje


def test_verificacion_correcta_y_usuario_sin_distinguir_espacios():
    assert auth.verificar(f"  {USUARIO} ", CLAVE) == (True, "")
    assert auth.verificar(USUARIO, CLAVE.upper())[0] is False


def test_autenticacion_desactivada_solo_con_variable_explicita(monkeypatch):
    monkeypatch.setenv("PANEL_AUTH_DISABLED", "true")
    at = _app()
    assert "Cargar demo" in [b.label for b in at.button]
