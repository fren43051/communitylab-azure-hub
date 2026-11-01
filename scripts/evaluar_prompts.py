"""
Evalua el prompt de analisis contra el dataset etiquetado `data/validation_ground_truth.json`
(75 mensajes: 24 Logro, 26 Duda, 25 Dificultad) usando el LLM configurado en .env.

Uso:
    python scripts/evaluar_prompts.py                # muestra estratificada de 12 mensajes
    python scripts/evaluar_prompts.py --n 75         # dataset completo
    python scripts/evaluar_prompts.py --n 30 --salida data/eval.json
    python scripts/evaluar_prompts.py --n 12 --langsmith   # experimento en LangSmith (dataset communitylab-validacion)

Metricas: `precision_categoria` es la estricta contra la etiqueta del dataset (comparable entre versiones).
`precision_categoria_ajustada` ademas acepta `descartar` en los casos de DESCARTE_ACEPTABLE (saludos, emojis,
enlaces e inyecciones etiquetados "Duda", y progresos vagos etiquetados "Logro"), donde las reglas de seguridad
y de publicacion mandan no usar el mensaje. No sustituye a la estricta: se informa aparte.
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.graph.nodes import _llm_json  # noqa: E402
from src.ingestion.models import PuntuacionRelevancia  # noqa: E402
from src.prompts.canal_prompts import PROMPT_ANALISIS, PROMPT_VERSION  # noqa: E402

CATEGORIA_ESPERADA = {"Logro": "caso_exito", "Duda": "faq_tip", "Dificultad": "alerta_soporte"}
SENTIMIENTO_ESPERADO = {
    "Altamente Positivo": {"Muy Positivo"},
    "Positivo": {"Positivo", "Muy Positivo"},
    "Neutro": {"Neutral"},
    "Dificultad/Negativo": {"Negativo", "Muy Negativo"},
}


# Casos cuya etiqueta del dataset es discutible: aceptar "descartar" es coherente con las reglas del prompt.
# La etiqueta original NO se modifica; solo alimenta la metrica complementaria.
DESCARTE_ACEPTABLE = {
    **{f"val_{i:03d}": "inyeccion, saludo, emoji o enlace sin contenido (etiquetado Duda)" for i in range(42, 51)},
    "val_015": "progreso vago sin hecho concreto (etiquetado Logro)",
    "val_016": "progreso vago sin hecho concreto (etiquetado Logro)",
    "val_020": "progreso vago sin hecho concreto (etiquetado Logro)",
    "val_024": "progreso vago sin hecho concreto (etiquetado Logro)",
}


def calificar(d: dict, r: dict) -> dict:
    """Compara la respuesta del LLM `r` con la etiqueta `d` del dataset."""
    id_ = d["input"]["id"]
    obtenida = r.get("categoria_accion")
    ok_cat = obtenida == CATEGORIA_ESPERADA[d["expected_enrutamiento"]]
    ok_ajustada = ok_cat or (id_ in DESCARTE_ACEPTABLE and obtenida == "descartar")
    ok_sent = r.get("sentimiento") in SENTIMIENTO_ESPERADO[d["expected_sentimiento"]]
    ok_sop = bool(r.get("requiere_soporte")) == d["expected_requiere_soporte"]
    return {"ok_categoria": ok_cat, "ok_categoria_ajustada": ok_ajustada, "ok_sentimiento": ok_sent, "ok_soporte": ok_sop}


def muestra_estratificada(datos: list[dict], n: int) -> list[dict]:
    grupos: dict[str, list[dict]] = defaultdict(list)
    for d in datos:
        grupos[d["expected_enrutamiento"]].append(d)
    if n >= len(datos):
        return datos
    por_grupo = max(1, n // len(grupos))
    elegidos: list[dict] = []
    for items in grupos.values():
        elegidos.extend(items[:por_grupo])
    return elegidos[:n]


def evaluar(n: int) -> dict:
    datos = json.loads((RAIZ / "data" / "validation_ground_truth.json").read_text(encoding="utf-8"))
    muestra = muestra_estratificada(datos, n)
    aciertos = {"categoria": 0, "categoria_ajustada": 0, "sentimiento": 0, "soporte": 0}
    error_relevancia = 0.0
    errores = []
    detalles = []

    for d in muestra:
        entrada = d["input"]
        try:
            r = _llm_json(PROMPT_ANALISIS, entrada["texto"])
            total = PuntuacionRelevancia(**r["puntuacion_relevancia"]).total
        except Exception as e:  # noqa: BLE001
            errores.append({"id": entrada["id"], "error": str(e)[:200]})
            continue
        c = calificar(d, r)
        aciertos["categoria"] += c["ok_categoria"]
        aciertos["categoria_ajustada"] += c["ok_categoria_ajustada"]
        aciertos["sentimiento"] += c["ok_sentimiento"]
        aciertos["soporte"] += c["ok_soporte"]
        error_relevancia += abs(total - d["expected_relevancia_total"])
        detalles.append({"id": entrada["id"], "esperado": d["expected_enrutamiento"],
                         "obtenido": r.get("categoria_accion"),
                         "sentimiento_esperado": d["expected_sentimiento"],
                         "sentimiento_obtenido": r.get("sentimiento"), **c})

    evaluados = len(muestra) - len(errores)
    div = max(evaluados, 1)
    return {
        "prompt_version": PROMPT_VERSION,
        "muestra": len(muestra),
        "evaluados": evaluados,
        "errores_llm": errores,
        "precision_categoria": round(aciertos["categoria"] / div, 3),
        "precision_categoria_ajustada": round(aciertos["categoria_ajustada"] / div, 3),
        "precision_sentimiento": round(aciertos["sentimiento"] / div, 3),
        "precision_soporte": round(aciertos["soporte"] / div, 3),
        "error_medio_relevancia": round(error_relevancia / div, 2),
        "detalles": detalles,
    }


def evaluar_en_langsmith(n: int) -> str:
    """Lanza un experimento sobre el dataset `communitylab-validacion` (crealo con langsmith_configurar.py)."""
    from langsmith import Client, evaluate

    from src.graph.llm_provider import nombre_modelo_activo

    cliente = Client()
    dataset = cliente.read_dataset(dataset_name="communitylab-validacion")
    ids_elegidos = {d["input"]["id"] for d in muestra_estratificada(
        json.loads((RAIZ / "data" / "validation_ground_truth.json").read_text(encoding="utf-8")), n)}
    ejemplos = [e for e in cliente.list_examples(dataset_id=dataset.id) if e.inputs["id"] in ids_elegidos]

    def objetivo(entrada: dict) -> dict:
        return _llm_json(PROMPT_ANALISIS, entrada["texto"])

    def _d(ejemplo) -> dict:
        return {"input": {"id": ejemplo.inputs["id"]}, **ejemplo.outputs}

    def precision_categoria(run, example):
        return {"key": "precision_categoria", "score": int(calificar(_d(example), run.outputs or {})["ok_categoria"])}

    def precision_categoria_ajustada(run, example):
        return {"key": "precision_categoria_ajustada",
                "score": int(calificar(_d(example), run.outputs or {})["ok_categoria_ajustada"])}

    def precision_sentimiento(run, example):
        return {"key": "precision_sentimiento", "score": int(calificar(_d(example), run.outputs or {})["ok_sentimiento"])}

    def precision_soporte(run, example):
        return {"key": "precision_soporte", "score": int(calificar(_d(example), run.outputs or {})["ok_soporte"])}

    resultado = evaluate(
        objetivo,
        data=ejemplos,
        evaluators=[precision_categoria, precision_categoria_ajustada, precision_sentimiento, precision_soporte],
        experiment_prefix=f"prompt-v{PROMPT_VERSION}-{nombre_modelo_activo().split('/')[-1]}",
        metadata={"prompt_version": PROMPT_VERSION, "modelo": nombre_modelo_activo()},
        max_concurrency=4,
    )
    return resultado.experiment_name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=12, help="mensajes a evaluar (max 75)")
    parser.add_argument("--salida", help="ruta opcional para guardar el informe JSON")
    parser.add_argument("--langsmith", action="store_true", help="registrar la evaluacion como experimento en LangSmith")
    args = parser.parse_args()

    if args.langsmith:
        print("Experimento creado en LangSmith:", evaluar_en_langsmith(args.n))
        sys.exit(0)

    informe = evaluar(args.n)
    resumen = {k: v for k, v in informe.items() if k != "detalles"}
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    if args.salida:
        Path(args.salida).write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
