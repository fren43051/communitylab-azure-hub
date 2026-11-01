"""
Deja configurado LangSmith para CommunityLab (idempotente: se puede ejecutar varias veces).

Crea o actualiza, en la cuenta de LANGSMITH_API_KEY:
  1. Dataset `communitylab-validacion` con los 75 mensajes de data/validation_ground_truth.json.
  2. Cola de anotacion `communitylab-revision-hitl` (el panel envia ahi las trazas aprobadas/rechazadas).
  3. Prompt `communitylab-analisis` en el Prompt Hub (para probarlo en el Playground).
  4. Regla automatica `communitylab-privacidad` sobre el proyecto de trazas: marca con feedback
     `posible_dato_personal` las trazas cuya salida contiene correos o telefonos (evaluador de codigo, sin tokens de LLM).
  5. Alertas de errores y latencia del proyecto, si LANGSMITH_ALERTAS_WEBHOOK_URL esta definida
     (LangSmith solo notifica por webhook, PagerDuty o Dynatrace, no por correo).

Uso:
    python scripts/langsmith_configurar.py
    python scripts/langsmith_configurar.py --sin-regla     # omite la regla automatica
"""
import argparse
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.config.observabilidad import COLA_REVISION, PROYECTO_POR_DEFECTO  # noqa: E402
from src.prompts.canal_prompts import PROMPT_ANALISIS, PROMPT_VERSION  # noqa: E402

NOMBRE_DATASET = "communitylab-validacion"
NOMBRE_PROMPT = "communitylab-analisis"
NOMBRE_REGLA = "communitylab-privacidad"

# Evaluador de codigo que LangSmith ejecuta sobre cada traza raiz nueva.
CODIGO_PRIVACIDAD = '''import re

def perform_eval(run):
    texto = str(run.get("outputs") or "")
    correo = re.search(r"[\\w.+-]+@[\\w-]+\\.[\\w.-]+", texto)
    telefono = re.search(r"(?<!\\d)(?:\\+?\\d[\\s-]?){9,13}(?!\\d)", texto)
    hallazgo = bool(correo or telefono)
    return {"posible_dato_personal": 1 if hallazgo else 0}
'''


def cliente():
    from langsmith import Client

    if not os.getenv("LANGSMITH_API_KEY"):
        sys.exit("Falta LANGSMITH_API_KEY (en .env o en el entorno).")
    return Client()


def configurar_dataset(c) -> str:
    datos = json.loads((RAIZ / "data" / "validation_ground_truth.json").read_text(encoding="utf-8"))
    if c.has_dataset(dataset_name=NOMBRE_DATASET):
        dataset = c.read_dataset(dataset_name=NOMBRE_DATASET)
        existentes = {e.inputs.get("id") for e in c.list_examples(dataset_id=dataset.id)}
        accion = "ya existia"
    else:
        dataset = c.create_dataset(
            NOMBRE_DATASET,
            description="Mensajes etiquetados de la comunidad (Logro/Duda/Dificultad) para evaluar el prompt de analisis.",
        )
        existentes = set()
        accion = "creado"
    nuevos = [d for d in datos if d["input"]["id"] not in existentes]
    if nuevos:
        c.create_examples(
            dataset_id=dataset.id,
            inputs=[{"id": d["input"]["id"], "texto": d["input"]["texto"]} for d in nuevos],
            outputs=[{k: v for k, v in d.items() if k.startswith("expected_")} for d in nuevos],
            metadata=[{"enrutamiento": d["expected_enrutamiento"], "notas": d.get("notas_etiquetado", "")} for d in nuevos],
        )
    return f"dataset `{NOMBRE_DATASET}` {accion}; ejemplos nuevos: {len(nuevos)} (total {len(existentes) + len(nuevos)})"


def configurar_cola(c) -> str:
    for cola in c.list_annotation_queues(name=COLA_REVISION):
        return f"cola `{COLA_REVISION}` ya existia"
    c.create_annotation_queue(
        name=COLA_REVISION,
        description="Trazas cuyo paquete fue aprobado o rechazado en el panel HITL. Revisa y corrige la decision.",
    )
    return f"cola `{COLA_REVISION}` creada"


def configurar_prompt(c) -> str:
    from langchain_core.prompts import ChatPromptTemplate

    # mustache: el prompt contiene llaves de JSON que f-string interpretaria como variables.
    plantilla = ChatPromptTemplate.from_messages(
        [("system", PROMPT_ANALISIS), ("human", "{{texto}}")], template_format="mustache",
    )
    try:
        url = c.push_prompt(
            NOMBRE_PROMPT, object=plantilla,
            description=f"Prompt de analisis de CommunityLab (version del repo: {PROMPT_VERSION})",
            tags=[f"v{PROMPT_VERSION}"],
        )
    except Exception as error:  # noqa: BLE001
        if "has not changed" in str(error):
            return f"prompt `{NOMBRE_PROMPT}` sin cambios desde el ultimo commit"
        raise
    return f"prompt `{NOMBRE_PROMPT}` publicado: {url}"


def configurar_regla(c) -> str:
    proyecto = os.getenv("LANGSMITH_PROJECT") or PROYECTO_POR_DEFECTO
    sesion = c.read_project(project_name=proyecto).id
    # La API de reglas no esta en el SDK: se usa REST.
    reglas = c.request_with_retries("GET", f"{c.api_url}/runs/rules", params={"session_id": str(sesion)}).json()
    if any(r.get("display_name") == NOMBRE_REGLA for r in reglas):
        return f"regla `{NOMBRE_REGLA}` ya existia"
    cuerpo = {
        "display_name": NOMBRE_REGLA,
        "session_id": str(sesion),
        "sampling_rate": 1.0,
        "filter": 'eq(is_root, true)',
        "is_enabled": True,
        "code_evaluators": [{"code": CODIGO_PRIVACIDAD, "language": "python"}],
    }
    r = c.request_with_retries("POST", f"{c.api_url}/runs/rules", json=cuerpo)
    return f"regla `{NOMBRE_REGLA}` creada ({r.status_code})"


ALERTAS = [
    {
        "name": "communitylab-errores", "description": "Mas de 3 trazas con error en la ultima hora.",
        "attribute": "error_count", "aggregation": "sum", "operator": "gte", "threshold": 3,
        "window_minutes": 60, "filter": "eq(is_root, true)",
    },
    {
        "name": "communitylab-latencia", "description": "Latencia media de un lote superior a 30 s en la ultima hora.",
        "attribute": "latency", "aggregation": "avg", "operator": "gte", "threshold": 30,
        "window_minutes": 60, "filter": "eq(is_root, true)",
    },
]


def configurar_alertas(c) -> str:
    url = os.getenv("LANGSMITH_ALERTAS_WEBHOOK_URL")
    if not url:
        return "alertas omitidas: define LANGSMITH_ALERTAS_WEBHOOK_URL (webhook de Teams, Slack, n8n...)"
    proyecto = os.getenv("LANGSMITH_PROJECT") or PROYECTO_POR_DEFECTO
    sesion = c.read_project(project_name=proyecto).id
    ruta = f"{c.api_url}/v1/platform/alerts/{sesion}"
    cabeceras = {"Content-Type": "application/json"}
    if os.getenv("LANGSMITH_ALERTAS_WEBHOOK_SECRET"):
        # El Webhook de n8n exige X-Webhook-Secret; el valor queda guardado en la alerta de LangSmith.
        cabeceras["X-Webhook-Secret"] = os.environ["LANGSMITH_ALERTAS_WEBHOOK_SECRET"]
    existentes = c.session.get(ruta, headers=c._headers).json().get("session_alert_rules") or []
    nombres = {(r.get("rule") or r).get("name") for r in existentes}
    creadas = []
    for regla in ALERTAS:
        if regla["name"] in nombres:
            continue
        cuerpo = {
            "rule": {**regla, "type": "threshold"},
            # La API exige `config` como texto JSON (con headers y body tambien como texto) y `project_name`.
            "actions": [{"target": "webhook", "config": json.dumps({
                "url": url, "project_name": proyecto,
                "headers": json.dumps(cabeceras),
                "body": json.dumps({"text": f"LangSmith: {regla['name']} - {regla['description']}"}),
            })}],
        }
        r = c.session.post(ruta, headers=c._headers, json=cuerpo)
        if r.status_code >= 300:
            raise RuntimeError(f"{regla['name']}: HTTP {r.status_code} {r.text[:200]}")
        creadas.append(regla["name"])
    return f"alertas creadas: {creadas or 'ninguna (ya existian)'}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sin-regla", action="store_true", help="no crear la regla automatica de privacidad")
    args = parser.parse_args()

    c = cliente()
    pasos = [configurar_dataset, configurar_cola, configurar_prompt, configurar_alertas]
    if not args.sin_regla:
        pasos.append(configurar_regla)
    for paso in pasos:
        try:
            print("OK  ", paso(c))
        except Exception as error:  # noqa: BLE001
            print("FALLO", paso.__name__, f"{type(error).__name__}: {str(error)[:300]}")
