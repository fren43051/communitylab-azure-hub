"""
Punto de entrada de la API HTTP de CommunityLab.
Expone /health para chequeo general y monta el router de webhooks.
Ejecutar con: uvicorn api.main:app --host 0.0.0.0 --port 8000
"""
import os

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from api.webhooks import router as webhooks_router

app = FastAPI(
    title="CommunityLab API",
    version="1.0.0",
    description="API HTTP para recibir lotes de interacciones (n8n, LinkedIn simulado, etc.) y procesarlos con el pipeline de CommunityLab.",
)

app.include_router(webhooks_router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def inicio() -> str:
    panel_url = os.getenv("PANEL_URL", "").strip()
    enlace_panel = f'<li><a href="{panel_url}">Panel de curaduría (Streamlit)</a></li>' if panel_url else ""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CommunityLab API</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 640px; margin: 4rem auto; padding: 0 1rem; color: #222; }}
    h1 {{ color: #0078d4; }}
    code {{ background: #f0f0f0; padding: 2px 6px; border-radius: 4px; }}
  </style>
</head>
<body>
  <h1>CommunityLab API</h1>
  <p>Servicio activo. Esta es una API: no tiene interfaz visual, solo endpoints.</p>
  <ul>
    <li><a href="/docs">Documentación interactiva (Swagger)</a></li>
    <li><a href="/health">Estado del servicio</a></li>
    {enlace_panel}
  </ul>
  <p>Webhook: <code>POST /api/webhooks/linkedin</code> (cabecera <code>X-Webhook-Secret</code>).</p>
</body>
</html>"""


@app.get("/health")
def health_check() -> dict:
    return {
        "status": "ok",
        "service": "communitylab-api",
    }
