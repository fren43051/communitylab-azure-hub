"""
Prueba el callback CommunityLab -> n8n (sentido inverso) con un paquete de ejemplo.

Ejecuta el mismo codigo que usa el panel al aprobar/rechazar (`registrar_aprendizaje`), pero con la
base de conocimiento y la memoria desactivadas para no consumir creditos de Azure.

Uso:
  python scripts/n8n_probar_callback.py [--url http://localhost:5678/webhook/communitylab-aprobacion]
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["KB_ENABLED"] = "false"
os.environ["MEMORY_ENABLED"] = "false"
os.environ.setdefault("SECRETS_BACKEND", "env")

URL_POR_DEFECTO = "http://localhost:5678/webhook/communitylab-aprobacion"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def paquete_de_ejemplo():
    from src.ingestion.models import (
        ActivosDistribucion, PaqueteDistribucion, PostLinkedIn, ResumenComunidad,
    )

    return PaqueteDistribucion(
        status="exito",
        resumen_comunidad=ResumenComunidad(
            total_interacciones_procesadas=1, registros_validos=1,
            sentimiento_predominante="Muy Positivo", temas_principales=["empleo", "LangGraph"],
        ),
        activos_distribucion_generados=ActivosDistribucion(
            post_linkedin=PostLinkedIn(
                titulo="De la comunidad a su primer empleo en datos",
                cuerpo="Una integrante consiguio su primer empleo como ingeniera de datos tras una sesion de LangGraph.",
                potencial_engagement="Alto", source_ids=["n8n-test-1"],
            ),
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.getenv("N8N_APPROVAL_WEBHOOK_URL") or URL_POR_DEFECTO)
    args = parser.parse_args()
    os.environ["N8N_APPROVAL_WEBHOOK_URL"] = args.url

    from src.storage.revision import aplicar_decision_revision, registrar_aprendizaje

    fallos = 0
    for estado, comentario in (("aprobado", "Listo para publicar"), ("rechazado", "Tono demasiado promocional")):
        paquete = aplicar_decision_revision(paquete_de_ejemplo(), estado, "fabian", comentario)
        resultado = registrar_aprendizaje(paquete, "2026-10-24", estado, "fabian", comentario)["n8n"]
        ok = resultado.get("status") == "enviado"
        fallos += 0 if ok else 1
        print(f"[{'OK' if ok else 'FALLO'}] {estado}: {json.dumps(resultado, ensure_ascii=False)[:600]}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
