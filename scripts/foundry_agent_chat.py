"""
Chat de consola con el agente de Azure AI Foundry.

Uso:
    python scripts/foundry_agent_chat.py "Hola, ¿qué herramientas tienes?"
    python scripts/foundry_agent_chat.py            # modo interactivo (Ctrl+C / 'salir' para terminar)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.graph.foundry_agent import FoundryAgentClient  # noqa: E402


def main() -> int:
    with FoundryAgentClient() as cliente:
        print(f"Agente: {cliente.agent_name}")
        if len(sys.argv) > 1:
            print(cliente.preguntar(" ".join(sys.argv[1:])))
            return 0
        try:
            while True:
                mensaje = input("Tú> ").strip()
                if mensaje.lower() in ("salir", "exit", "quit"):
                    break
                if mensaje:
                    print(f"Agente> {cliente.preguntar(mensaje)}\n")
        except (KeyboardInterrupt, EOFError):
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
