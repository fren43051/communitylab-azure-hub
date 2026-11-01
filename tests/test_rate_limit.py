"""Limite de peticiones por cliente del webhook (ventana deslizante en memoria)."""
from fastapi.testclient import TestClient

from api import webhooks
from api.main import app

URL = "/api/webhooks/linkedin"
PAYLOAD = {"origen_comunidad": "x", "periodo_referencia": "p", "interacciones": []}


def test_supera_el_limite_y_responde_429_con_retry_after(monkeypatch):
    monkeypatch.setenv("WEBHOOK_RATE_LIMIT_POR_MIN", "3")
    cliente = TestClient(app)

    for _ in range(3):
        assert cliente.post(URL, json=PAYLOAD).status_code == 401  # sin secreto, pero cuenta

    r = cliente.post(URL, json=PAYLOAD)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1


def test_el_limite_es_por_cliente(monkeypatch):
    monkeypatch.setenv("WEBHOOK_RATE_LIMIT_POR_MIN", "1")
    cliente = TestClient(app)

    assert cliente.post(URL, json=PAYLOAD, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 401
    assert cliente.post(URL, json=PAYLOAD, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    assert cliente.post(URL, json=PAYLOAD, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 401


def test_cero_desactiva_el_limite(monkeypatch):
    monkeypatch.setenv("WEBHOOK_RATE_LIMIT_POR_MIN", "0")
    cliente = TestClient(app)

    for _ in range(10):
        assert cliente.post(URL, json=PAYLOAD).status_code == 401


def test_la_ventana_se_libera_con_el_tiempo(monkeypatch):
    monkeypatch.setenv("WEBHOOK_RATE_LIMIT_POR_MIN", "1")
    reloj = [1000.0]
    monkeypatch.setattr(webhooks.time, "monotonic", lambda: reloj[0])
    cliente = TestClient(app)

    assert cliente.post(URL, json=PAYLOAD).status_code == 401
    assert cliente.post(URL, json=PAYLOAD).status_code == 429
    reloj[0] += 61
    assert cliente.post(URL, json=PAYLOAD).status_code == 401


def test_no_se_rastrean_mas_clientes_de_los_permitidos(monkeypatch):
    monkeypatch.setenv("WEBHOOK_RATE_LIMIT_POR_MIN", "5")
    monkeypatch.setattr(webhooks, "_MAX_CLIENTES_RASTREADOS", 3)
    cliente = TestClient(app)

    for i in range(10):
        cliente.post(URL, json=PAYLOAD, headers={"X-Forwarded-For": f"10.0.0.{i}"})

    assert len(webhooks._PETICIONES) <= 3
