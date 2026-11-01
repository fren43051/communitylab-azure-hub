"""
Convierte en ejemplos de un dataset las trazas que el panel HITL aprobo (feedback `decision_humana` = 1).

Asi el dataset de evaluacion crece con casos reales de la comunidad (ya anonimizados en la traza:
correos, telefonos y autores enmascarados). Revisa antes en la cola `communitylab-revision-hitl`
y corrige lo que haga falta; el script solo toma trazas aprobadas y no repite las ya anadidas.

Uso:
    python scripts/langsmith_dataset_aprobados.py              # anade las nuevas
    python scripts/langsmith_dataset_aprobados.py --simular    # solo cuenta, sin escribir
"""
import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.config.observabilidad import CLAVE_FEEDBACK_DECISION, PROYECTO_POR_DEFECTO  # noqa: E402

NOMBRE_DATASET = "communitylab-casos-aprobados"


def principal(simular: bool) -> str:
    from langsmith import Client

    if not os.getenv("LANGSMITH_API_KEY"):
        sys.exit("Falta LANGSMITH_API_KEY (en .env o en el entorno).")
    c = Client()
    proyecto = os.getenv("LANGSMITH_PROJECT") or PROYECTO_POR_DEFECTO
    filtro = f'and(eq(is_root, true), eq(feedback_key, "{CLAVE_FEEDBACK_DECISION}"), eq(feedback_score, 1))'
    aprobadas = list(c.list_runs(project_name=proyecto, filter=filtro))

    if c.has_dataset(dataset_name=NOMBRE_DATASET):
        dataset = c.read_dataset(dataset_name=NOMBRE_DATASET)
        ya = {str((e.metadata or {}).get("run_id")) for e in c.list_examples(dataset_id=dataset.id)}
    else:
        dataset, ya = None, set()
    nuevas = [r for r in aprobadas if str(r.id) not in ya]
    if simular or not nuevas:
        return f"{len(aprobadas)} trazas aprobadas, {len(nuevas)} nuevas para anadir (simulacion={simular})"
    if dataset is None:
        dataset = c.create_dataset(
            NOMBRE_DATASET, description="Lotes reales aprobados por el curador en el panel HITL (datos anonimizados).",
        )
    for r in nuevas:
        c.create_example(
            dataset_id=dataset.id, inputs=r.inputs or {}, outputs=r.outputs or {},
            metadata={"run_id": str(r.id), **(r.extra or {}).get("metadata", {})},
        )
    return f"{len(nuevas)} ejemplos nuevos en `{NOMBRE_DATASET}` (de {len(aprobadas)} trazas aprobadas)"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simular", action="store_true", help="solo cuenta las trazas, sin escribir")
    print(principal(parser.parse_args().simular))
