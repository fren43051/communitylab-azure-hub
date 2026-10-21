"""
Evalua el prompt de analisis contra el dataset etiquetado `data/validation_ground_truth.json`
(75 mensajes: 24 Logro, 26 Duda, 25 Dificultad) usando el LLM configurado en .env.

Uso:
    python scripts/evaluar_prompts.py                # muestra estratificada de 12 mensajes
    python scripts/evaluar_prompts.py --n 75         # dataset completo
    python scripts/evaluar_prompts.py --n 30 --salida data/eval.json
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
    aciertos = {"categoria": 0, "sentimiento": 0, "soporte": 0}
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
        ok_cat = r.get("categoria_accion") == CATEGORIA_ESPERADA[d["expected_enrutamiento"]]
        ok_sent = r.get("sentimiento") in SENTIMIENTO_ESPERADO[d["expected_sentimiento"]]
        ok_sop = bool(r.get("requiere_soporte")) == d["expected_requiere_soporte"]
        aciertos["categoria"] += ok_cat
        aciertos["sentimiento"] += ok_sent
        aciertos["soporte"] += ok_sop
        error_relevancia += abs(total - d["expected_relevancia_total"])
        detalles.append({"id": entrada["id"], "esperado": d["expected_enrutamiento"],
                         "obtenido": r.get("categoria_accion"), "ok_categoria": ok_cat})

    evaluados = len(muestra) - len(errores)
    div = max(evaluados, 1)
    return {
        "prompt_version": PROMPT_VERSION,
        "muestra": len(muestra),
        "evaluados": evaluados,
        "errores_llm": errores,
        "precision_categoria": round(aciertos["categoria"] / div, 3),
        "precision_sentimiento": round(aciertos["sentimiento"] / div, 3),
        "precision_soporte": round(aciertos["soporte"] / div, 3),
        "error_medio_relevancia": round(error_relevancia / div, 2),
        "detalles": detalles,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=12, help="mensajes a evaluar (max 75)")
    parser.add_argument("--salida", help="ruta opcional para guardar el informe JSON")
    args = parser.parse_args()

    informe = evaluar(args.n)
    resumen = {k: v for k, v in informe.items() if k != "detalles"}
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    if args.salida:
        Path(args.salida).write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
