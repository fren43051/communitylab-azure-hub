"""Comprueba los workflows de n8n de docs/: autenticacion de los Webhook e idempotencia del nodo de ingesta."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parent.parent / "docs"
WORKFLOWS = ["n8n_workflow_communitylab.json", "n8n_workflow_aprobacion.json"]


def _cargar(nombre: str) -> dict:
    return json.loads((DOCS / nombre).read_text(encoding="utf-8"))


@pytest.mark.parametrize("nombre", WORKFLOWS)
def test_webhooks_de_n8n_exigen_header_auth(nombre):
    webhooks = [n for n in _cargar(nombre)["nodes"] if n["type"] == "n8n-nodes-base.webhook"]
    assert webhooks
    for nodo in webhooks:
        assert nodo["parameters"].get("authentication") == "headerAuth", nodo["name"]
        assert "httpHeaderAuth" in nodo.get("credentials", {}), nodo["name"]


def _ejecutar_nodo_normalizar(eventos: list[dict]) -> dict:
    codigo = next(n for n in _cargar("n8n_workflow_communitylab.json")["nodes"]
                  if n["name"] == "Normalizar al contrato")["parameters"]["jsCode"]
    script = (
        "const items = JSON.parse(require('fs').readFileSync(0, 'utf8')).map((json) => ({ json }));\n"
        "const $input = { all: () => items };\n"
        f"const resultado = (function ($input) {{\n{codigo}\n}})($input);\n"
        "console.log(JSON.stringify(resultado[0].json));\n"
    )
    salida = subprocess.run(
        ["node", "-e", script], input=json.dumps(eventos), capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert salida.returncode == 0, salida.stderr
    return json.loads(salida.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js no esta instalado")
def test_ingesta_n8n_es_determinista_para_eventos_sin_id():
    eventos = [
        {"authorName": "Ana", "comment": "¿Cómo se despliega LangGraph?"},
        {"authorName": "Luis", "comment": "Gracias por el taller", "createdAt": "2026-10-20T10:00:00Z"},
        {"authorName": "Ana", "comment": "¿Cómo se despliega LangGraph?"},
    ]
    primero = _ejecutar_nodo_normalizar(eventos)
    segundo = _ejecutar_nodo_normalizar(eventos)
    # Mismo evento reenviado => mismo lote exacto (la API calcula su huella sobre este JSON).
    assert primero == segundo
    ids = [i["id"] for i in primero["interacciones"]]
    assert len(set(ids)) == 3  # el mismo comentario repetido dentro del lote no colisiona
    assert "fecha" not in primero["interacciones"][0]  # sin createdAt no se inventa una fecha con la hora actual
    assert primero["periodo_referencia"] == "2026-10-20"
    assert primero["request_id"].startswith("linkedin-")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js no esta instalado")
def test_ingesta_n8n_respeta_ids_del_emisor_y_distingue_eventos_distintos():
    con_id = _ejecutar_nodo_normalizar([{"id": "evt-1", "authorName": "Ana", "comment": "Hola comunidad"}])
    assert con_id["interacciones"][0]["id"] == "evt-1"
    a = _ejecutar_nodo_normalizar([{"authorName": "Ana", "comment": "Primer comentario"}])
    b = _ejecutar_nodo_normalizar([{"authorName": "Ana", "comment": "Otro comentario distinto"}])
    assert a["interacciones"][0]["id"] != b["interacciones"][0]["id"]
