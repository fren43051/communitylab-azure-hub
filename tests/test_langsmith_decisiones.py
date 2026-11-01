import sys
import types
import uuid

import pytest

from src.config import observabilidad


class _ClienteFalso:
    def __init__(self, colas=("cola-1",)):
        self.feedback = []
        self.en_cola = []
        self._colas = colas

    def read_project(self, project_name):
        return types.SimpleNamespace(id="proyecto-1")

    def create_feedback(self, run_id, **kwargs):
        self.feedback.append((run_id, kwargs))

    def list_annotation_queues(self, name=None):
        return [types.SimpleNamespace(id=c) for c in self._colas]

    def add_runs_to_annotation_queue(self, cola_id, run_ids):
        self.en_cola.append((cola_id, run_ids))


@pytest.fixture
def cliente_falso(monkeypatch):
    falso = _ClienteFalso()
    modulo = types.ModuleType("langsmith")
    modulo.Client = lambda: falso
    monkeypatch.setitem(sys.modules, "langsmith", modulo)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    return falso


def test_sin_trazado_no_hace_nada(monkeypatch):
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    assert observabilidad.registrar_decision_langsmith(uuid.uuid4(), "aprobado")["status"] == "omitido"


def test_sin_run_id_no_hace_nada(cliente_falso):
    assert observabilidad.registrar_decision_langsmith(None, "aprobado")["status"] == "omitido"
    assert cliente_falso.feedback == []


def test_aprobado_puntua_1_y_va_a_la_cola(cliente_falso):
    run_id = uuid.uuid4()
    r = observabilidad.registrar_decision_langsmith(run_id, "aprobado", "ana", "ok")
    assert r == {"status": "registrado", "en_cola": True}
    id_, datos = cliente_falso.feedback[0]
    assert id_ == run_id
    assert datos["key"] == observabilidad.CLAVE_FEEDBACK_DECISION and datos["score"] == 1
    assert datos["session_id"] == "proyecto-1"
    assert cliente_falso.en_cola == [("cola-1", [run_id])]


def test_rechazado_puntua_0(cliente_falso):
    observabilidad.registrar_decision_langsmith(uuid.uuid4(), "rechazado", "ana", "tono flojo")
    assert cliente_falso.feedback[0][1]["score"] == 0


def test_un_fallo_de_langsmith_no_rompe_la_decision(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    modulo = types.ModuleType("langsmith")

    def falla():
        raise RuntimeError("sin red")

    modulo.Client = falla
    monkeypatch.setitem(sys.modules, "langsmith", modulo)
    r = observabilidad.registrar_decision_langsmith(uuid.uuid4(), "aprobado")
    assert r["status"] == "error"
