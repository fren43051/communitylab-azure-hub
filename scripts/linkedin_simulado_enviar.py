"""
Envia comentarios simulados de LinkedIn al webhook de n8n.

Imita el formato que entregaria LinkedIn (id, authorName, comment, createdAt). n8n los normaliza
y los manda a la API de Azure. Sirve para demos y pruebas sin credenciales reales de LinkedIn.

Fuentes:
  simulado    data/linkedin_simulado.json (8 comentarios, por defecto)
  validacion  data/validation_ground_truth.json (los 75 mensajes etiquetados), convertidos al
              formato de LinkedIn y enviados en tandas (--tanda, 25 por defecto)

Uso:
  python scripts/linkedin_simulado_enviar.py [--url http://localhost:5678/webhook/linkedin-events]
                                             [--fuente simulado|validacion] [--tanda 25]
                                             [--max 3] [--dry-run]

Si el Webhook de n8n exige Header Auth, el secreto se toma de N8N_CALLBACK_SECRET (variable de entorno) y se envia
en la cabecera X-Webhook-Secret. Valor: az keyvault secret show --vault-name <vault> --name communitylab-n8n-callback-secret
"""
import argparse
import json
import os
import sys
from pathlib import Path

import httpx

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO = RAIZ / "data" / "linkedin_simulado.json"
ARCHIVO_VALIDACION = RAIZ / "data" / "validation_ground_truth.json"
URL_POR_DEFECTO = "http://localhost:5678/webhook/linkedin-events"


def cargar_validacion() -> list:
    """Convierte los mensajes etiquetados al formato de LinkedIn que normaliza n8n."""
    casos = json.loads(ARCHIVO_VALIDACION.read_text(encoding="utf-8"))
    return [
        {
            "id": caso["input"]["id"],
            "authorName": caso["input"]["autor"],
            "comment": caso["input"]["texto"],
            "createdAt": caso["input"]["metadata_origen"]["fecha"],
        }
        for caso in casos
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=URL_POR_DEFECTO)
    parser.add_argument("--fuente", choices=["simulado", "validacion"], default="simulado",
                        help="simulado = 8 comentarios; validacion = los 75 etiquetados")
    parser.add_argument("--tanda", type=int, default=25, help="Eventos por envio a n8n")
    parser.add_argument("--max", type=int, default=0, help="Enviar solo los primeros N eventos (0 = todos)")
    parser.add_argument("--dry-run", action="store_true", help="Solo muestra lo que se enviaria")
    args = parser.parse_args()

    if args.fuente == "validacion":
        eventos = cargar_validacion()
    else:
        eventos = json.loads(ARCHIVO.read_text(encoding="utf-8"))
    if args.max > 0:
        eventos = eventos[: args.max]
    print(f"{len(eventos)} comentarios simulados de LinkedIn ({args.fuente}) -> {args.url}")
    if args.dry_run:
        print(json.dumps(eventos, ensure_ascii=False, indent=2))
        return 0

    cabeceras = {}
    secreto = os.getenv("N8N_CALLBACK_SECRET", "").strip()
    if secreto:
        cabeceras["X-Webhook-Secret"] = secreto
    else:
        print("[AVISO] N8N_CALLBACK_SECRET no definido: si el Webhook exige Header Auth, n8n respondera 403.")

    tanda = max(1, args.tanda)
    fallos = 0
    for inicio in range(0, len(eventos), tanda):
        lote = eventos[inicio:inicio + tanda]
        print(f"--- Tanda {inicio // tanda + 1}: {len(lote)} eventos ---")
        try:
            respuesta = httpx.post(args.url, json=lote, headers=cabeceras, timeout=300)
        except httpx.HTTPError as error:
            print(f"[FALLO] No se pudo contactar con n8n: {error}")
            fallos += 1
            continue
        print(f"HTTP {respuesta.status_code}")
        try:
            print(json.dumps(respuesta.json(), ensure_ascii=False, indent=2)[:3000])
        except ValueError:
            print(respuesta.text[:1000])
        fallos += 0 if respuesta.is_success else 1
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
