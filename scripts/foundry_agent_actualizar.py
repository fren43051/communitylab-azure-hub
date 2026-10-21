"""
Publica en Azure AI Foundry una nueva version del agente con las instrucciones
de `src/prompts/foundry_agent_instructions.md`, conservando modelo, herramientas,
base de conocimiento y memoria de la version vigente.

Uso:
    python scripts/foundry_agent_actualizar.py            # crea nueva version
    python scripts/foundry_agent_actualizar.py --dry-run  # solo muestra el cambio
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.graph.foundry_agent import AGENTE_POR_DEFECTO, ENDPOINT_POR_DEFECTO, _crear_credencial  # noqa: E402

RUTA_INSTRUCCIONES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "src", "prompts", "foundry_agent_instructions.md",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    from azure.ai.projects import AIProjectClient

    endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT") or ENDPOINT_POR_DEFECTO
    agente = os.getenv("FOUNDRY_AGENT_NAME") or AGENTE_POR_DEFECTO
    with open(RUTA_INSTRUCCIONES, encoding="utf-8") as f:
        instrucciones = f.read().strip()

    with AIProjectClient(endpoint=endpoint, credential=_crear_credencial(), allow_preview=True) as proyecto:
        actual = proyecto.agents.get(agente).versions.latest
        definicion = actual.definition
        print(f"Version actual: {actual.version} | modelo: {definicion.model}")
        if definicion.instructions == instrucciones:
            print("Las instrucciones ya estan actualizadas.")
            return 0
        if args.dry_run:
            print(f"[dry-run] Se publicarian {len(instrucciones)} caracteres de instrucciones.")
            return 0
        definicion.instructions = instrucciones
        nueva = proyecto.agents.create_version(agent_name=agente, definition=definicion)
        print(f"Nueva version publicada: {nueva.version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
