"""
Juez LLM sobre una muestra de trazas de LangSmith (por defecto el 10 % de las de las ultimas 24 h).

Para cada traza muestreada pide al LLM activo (LLM_PROVIDER, por ejemplo Nebius) que puntue lo generado
(caso de exito / FAQ) frente al mensaje original y guarda el resultado como feedback de la traza:
  - juez_fidelidad:       1 si el texto generado es fiel al mensaje original, 0 si lo contradice o lo exagera.
  - juez_sin_invenciones: 1 si no inventa cifras, nombres, empresas o hechos que no estan en el mensaje.
  - juez_tono:            1 si el tono es profesional, cercano y apto para publicar.

Corre en tu equipo con tus propias claves (no se guarda ninguna clave de modelo en LangSmith). Las trazas ya estan
anonimizadas, asi que el juez no ve correos ni telefonos. No repite trazas ya juzgadas.

Uso:
    python scripts/langsmith_juez.py                   # 10 % de las ultimas 24 h
    python scripts/langsmith_juez.py --tasa 0.2 --horas 72
    python scripts/langsmith_juez.py --simular         # solo cuenta, sin llamar al modelo ni escribir
"""
import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.config.observabilidad import PROYECTO_POR_DEFECTO  # noqa: E402

CLAVES_JUEZ = ("juez_fidelidad", "juez_sin_invenciones", "juez_tono")

PROMPT_JUEZ = """Eres un revisor estricto de contenido para una comunidad profesional. Recibes el MENSAJE ORIGINAL de un miembro
y el CONTENIDO GENERADO a partir de el (post de LinkedIn, FAQ o similar). Evalua solo con lo que ves; no supongas nada.

Responde SOLO un JSON con esta forma exacta:
{"fidelidad": 0 o 1, "sin_invenciones": 0 o 1, "tono": 0 o 1, "motivo": "frase breve en espanol"}

Criterios:
- fidelidad = 1 si el contenido refleja lo que dice el mensaje sin contradecirlo ni exagerarlo.
- sin_invenciones = 1 si NO aparecen cifras, nombres, empresas, fechas o hechos que no esten en el mensaje original.
- tono = 1 si es profesional, cercano y apto para publicar (sin ofensas, sin promesas irreales, sin datos de contacto)."""


def muestrear(runs: list, tasa: float, semilla: int | None = None) -> list:
    """Elige ~tasa de las trazas (al menos una si hay alguna y tasa > 0). Reproducible con `semilla`."""
    if not runs or tasa <= 0:
        return []
    n = max(1, round(len(runs) * min(tasa, 1.0)))
    return random.Random(semilla).sample(runs, n)


def extraer_textos(inputs: dict | None, outputs: dict | None) -> tuple[str, str]:
    """Mensajes originales del lote y contenido generado (activos) de una traza raiz del grafo."""
    lote = (inputs or {}).get("lote") or {}
    originales = "\n".join(f"- {i.get('texto', '')}" for i in lote.get("interacciones", []) if isinstance(i, dict))
    activos = (outputs or {}).get("activos_generados") or []
    return originales.strip(), json.dumps(activos, ensure_ascii=False)[:4000] if activos else ""


def calificar(respuesta: dict) -> dict[str, tuple[int, str]]:
    """Convierte la respuesta del juez en {clave_feedback: (puntuacion 0/1, comentario)}. Falla si el formato no es valido."""
    motivo = str(respuesta.get("motivo") or "")[:300]
    resultado = {}
    for clave, campo in zip(CLAVES_JUEZ, ("fidelidad", "sin_invenciones", "tono")):
        valor = respuesta[campo]
        if valor not in (0, 1, True, False):
            raise ValueError(f"valor no valido en `{campo}`: {valor!r}")
        resultado[clave] = (int(valor), motivo)
    return resultado


def principal(tasa: float, horas: int, simular: bool, semilla: int | None) -> str:
    from langsmith import Client

    if not os.getenv("LANGSMITH_API_KEY"):
        sys.exit("Falta LANGSMITH_API_KEY (en .env o en el entorno).")
    c = Client()
    proyecto = os.getenv("LANGSMITH_PROJECT") or PROYECTO_POR_DEFECTO
    desde = datetime.now(timezone.utc) - timedelta(hours=horas)
    # Solo trazas con mensaje original Y contenido generado (las de Studio traen solo un nombre de archivo).
    raices = [r for r in c.list_runs(project_name=proyecto, is_root=True, start_time=desde, error=False)
              if r.name == "CommunityLab" and all(extraer_textos(r.inputs, r.outputs))]
    ya = {str(f.run_id) for f in c.list_feedback(run_ids=[r.id for r in raices], feedback_key=[CLAVES_JUEZ[0]])} if raices else set()
    candidatas = [r for r in raices if str(r.id) not in ya]
    elegidas = muestrear(candidatas, tasa, semilla)
    if simular or not elegidas:
        return (f"{len(raices)} trazas con contenido en {horas} h, {len(candidatas)} sin juzgar, "
                f"{len(elegidas)} elegidas (simulacion={simular})")

    from src.graph.nodes import _llm_json

    juzgadas, fallos = 0, []
    for r in elegidas:
        originales, generado = extraer_textos(r.inputs, r.outputs)
        try:
            notas = calificar(_llm_json(PROMPT_JUEZ, f"MENSAJE ORIGINAL:\n{originales}\n\nCONTENIDO GENERADO:\n{generado}"))
        except Exception as error:  # noqa: BLE001
            fallos.append(f"{str(r.id)[:8]}: {type(error).__name__}")
            continue
        for clave, (puntuacion, comentario) in notas.items():
            c.create_feedback(run_id=r.id, key=clave, score=puntuacion, comment=comentario, source_info={"juez": "llm-local"})
        juzgadas += 1
    return f"{juzgadas} trazas juzgadas de {len(elegidas)} elegidas ({len(candidatas)} candidatas); fallos: {fallos or 'ninguno'}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasa", type=float, default=0.1, help="fraccion de trazas a juzgar (0.1 = 10 %%)")
    parser.add_argument("--horas", type=int, default=24, help="ventana de busqueda en horas")
    parser.add_argument("--simular", action="store_true", help="solo cuenta, sin llamar al modelo ni escribir")
    parser.add_argument("--semilla", type=int, help="semilla del muestreo (reproducible)")
    args = parser.parse_args()
    print(principal(args.tasa, args.horas, args.simular, args.semilla))
