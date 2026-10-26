"""
Verificacion completa de CommunityLab (para mostrar en pantalla / grabar con OBS).

Ejecuta, una tras otra, todas las comprobaciones que demuestran que el proyecto funciona de
punta a punta y termina con una tabla resumen (codigo de salida 0 si todo paso).

No se llama test_*.py a proposito: pytest NO lo recoge. Se ejecuta a mano:

    python tests/verificacion_completa.py                  # todo, contra Azure (API y panel desplegados)
    python tests/verificacion_completa.py --pausa 2        # pausa de 2 s entre pasos (mejor para grabar)
    python tests/verificacion_completa.py --rapido         # omite pytest y la llamada real al LLM
    python tests/verificacion_completa.py --con-agente     # incluye el agente de Azure AI Foundry
    python tests/verificacion_completa.py --abrir-panel    # al final abre el panel en el navegador
    python tests/verificacion_completa.py --local          # API/panel locales (localhost:8000 / 8501)

Requisitos: `az login` hecho (Key Vault, Blob Storage y LLM usan tu sesion de Azure).
No imprime ningun secreto: solo nombres, longitudes y estados.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import httpx  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAIZ / ".env")

URL_API_AZURE = os.getenv("COMMUNITYLAB_API_URL", "")
URL_PANEL_AZURE = os.getenv("COMMUNITYLAB_PANEL_URL", "")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

VERDE, ROJO, AMARILLO, AZUL, GRIS, NEGRITA, FIN = (
    "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[90m", "\033[1m", "\033[0m",
)
if os.name == "nt":
    os.system("")  # activa colores ANSI en la consola de Windows


@dataclass
class Resultado:
    nombre: str
    estado: str  # OK | FALLO | OMITIDO
    detalle: str = ""
    segundos: float = 0.0


@dataclass
class Contexto:
    args: argparse.Namespace
    url_api: str
    url_panel: str
    resultados: list[Resultado] = field(default_factory=list)
    paquete: object | None = None
    storage: dict = field(default_factory=dict)
    webhook_secret: str | None = None


def linea(caracter: str = "─", ancho: int = 78) -> str:
    return caracter * ancho


def imprimir_titulo(numero: int, total: int, titulo: str) -> None:
    print(f"\n{AZUL}{NEGRITA}{linea('═')}\n  PASO {numero}/{total} · {titulo}\n{linea('═')}{FIN}")


def ok(texto: str) -> None:
    print(f"  {VERDE}✔{FIN} {texto}")


def info(texto: str) -> None:
    print(f"  {GRIS}•{FIN} {texto}")


def aviso(texto: str) -> None:
    print(f"  {AMARILLO}!{FIN} {texto}")


class Fallo(Exception):
    """Una comprobacion no se cumplio."""


def exigir(condicion: bool, mensaje_ok: str, mensaje_fallo: str) -> None:
    if not condicion:
        raise Fallo(mensaje_fallo)
    ok(mensaje_ok)


# ---------------------------------------------------------------------------- pasos
def paso_secretos(ctx: Contexto) -> str:
    from src.config.secrets import SECRETS_EN_VAULT, backend_activo, obtener_secreto

    info(f"Backend de secretos: {backend_activo()}")
    esenciales = ["AZURE_OPENAI_API_KEY", "WEBHOOK_SECRET", "PANEL_USER", "PANEL_PASSWORD",
                  "DB_CONNECTION_STRING", "AZURE_STORAGE_CONNECTION_STRING"]
    leidos, ausentes = 0, []
    for variable in SECRETS_EN_VAULT:
        valor = obtener_secreto(variable)
        if variable == "WEBHOOK_SECRET":
            ctx.webhook_secret = valor
        if valor:
            leidos += 1
            if variable in esenciales:
                ok(f"{variable:34} -> {SECRETS_EN_VAULT[variable]} (len={len(valor)})")
        elif variable in esenciales:
            ausentes.append(variable)
            aviso(f"{variable} no configurado")
    exigir(leidos > 0, f"{leidos} secretos leidos de Key Vault", "No se pudo leer ningun secreto")
    exigir(bool(ctx.webhook_secret), "Secreto del webhook disponible", "Falta WEBHOOK_SECRET")
    return f"{leidos} secretos leidos"


def paso_pytest(ctx: Contexto) -> str:
    info("Ejecutando la suite de pruebas automatizadas (pytest)...")
    proceso = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    salida = (proceso.stdout or "").strip().splitlines()
    for texto in salida[-6:]:
        info(texto)
    resumen = salida[-1] if salida else "sin salida"
    exigir(proceso.returncode == 0, f"pytest: {resumen}", f"pytest fallo: {resumen}")
    return resumen


def paso_ingesta(ctx: Contexto) -> str:
    from src.ingestion.loader import cargar_json

    demos = ["interacciones_ejemplo.json", "demo_01_contratacion.json",
             "demo_02_faq_langgraph.json", "demo_03_mixto_invalido.json"]
    total_validas = total_rechazadas = 0
    for nombre in demos:
        lote, rechazados = cargar_json(str(RAIZ / "data" / nombre))
        total_validas += len(lote.interacciones)
        total_rechazadas += len(rechazados)
        ok(f"{nombre:34} validas={len(lote.interacciones)} aisladas={len(rechazados)}")
    lote3, rech3 = cargar_json(str(RAIZ / "data" / "demo_03_mixto_invalido.json"))
    exigir(len(rech3) >= 1 and len(lote3.interacciones) >= 1,
           "El registro corrupto se aisla sin tumbar el lote (demo_03)",
           "demo_03 deberia aislar el registro vacio y conservar los validos")
    return f"{total_validas} validas, {total_rechazadas} aisladas"


def paso_pipeline(ctx: Contexto) -> str:
    from src.graph.build_graph import construir_grafo
    from src.graph.llm_provider import nombre_modelo_activo
    from src.ingestion.loader import cargar_json

    lote, rechazados = cargar_json(str(RAIZ / "data" / "demo_03_mixto_invalido.json"))
    info(f"Modelo activo: {nombre_modelo_activo()} · interacciones: {len(lote.interacciones)}")
    info("LangGraph: analizar -> enrutar -> generar activos -> consolidar -> guardar (llamada real al LLM)...")
    inicio = time.perf_counter()
    resultado = construir_grafo().invoke({
        "lote": lote, "rechazados": rechazados, "analisis": [],
        "activos_generados": [], "paquete_final": None, "storage_resultado": None,
    })
    paquete = resultado["paquete_final"]
    ctx.paquete = paquete
    resumen = paquete.resumen_comunidad
    info(f"Tiempo: {time.perf_counter() - inicio:.1f} s")
    exigir(resumen.total_interacciones_procesadas >= 1, f"Procesadas: {resumen.total_interacciones_procesadas}",
           "El pipeline no proceso ninguna interaccion")
    ok(f"Validas={resumen.registros_validos} · Rechazadas={resumen.registros_rechazados} · "
       f"Sentimiento={resumen.sentimiento_predominante}")
    activos = paquete.activos_distribucion_generados
    generados = [n for n, v in (("post LinkedIn", activos.post_linkedin),
                                ("newsletter", activos.destaque_newsletter_semanal),
                                ("FAQ", activos.sugerencia_contenido_faq)) if v]
    exigir(bool(generados), f"Activos generados: {', '.join(generados)}", "No se genero ningun activo")
    if activos.post_linkedin:
        info(f"Post LinkedIn: «{activos.post_linkedin.titulo}»")
    ctx.storage = resultado.get("storage_resultado") or {}
    return f"{len(generados)} activos con {nombre_modelo_activo()}"


def paso_blob(ctx: Contexto) -> str:
    storage = getattr(ctx, "storage", None)
    exigir(bool(storage), "Hay resultado de almacenamiento del pipeline",
           "No hay resultado de storage (el paso del pipeline no se ejecuto)")
    estado = storage.get("status")
    info(f"Contenedor: {storage.get('contenedor')} · objeto: {storage.get('ruta_objeto')}")
    exigir(estado == "guardado_con_exito", "Paquete guardado en Blob Storage y releido con exito",
           f"Blob Storage fallo: {storage.get('detalle_error') or estado}")
    return str(storage.get("ruta_objeto"))


def paso_base_datos(ctx: Contexto) -> str:
    from src.storage.azure_db import consultar_estadisticas_db, obtener_conexion_db

    conn = obtener_conexion_db()
    motor = "SQLite local" if conn.__class__.__module__.startswith("sqlite3") else "PostgreSQL (Azure)"
    conn.close()
    info(f"Motor de base de datos: {motor}")
    stats = consultar_estadisticas_db()
    ok(f"Tablas communitylab_interacciones ({stats['total_interacciones_guardadas']}) y "
       f"communitylab_paquetes ({stats['total_paquetes_guardados']}) accesibles")
    if not stats["total_interacciones_guardadas"] and not stats["total_paquetes_guardados"]:
        aviso("Las tablas estan vacias: este paso solo prueba que existen. La persistencia se exige en el paso del webhook.")
    return motor


def _exigir_filas_del_lote(periodo: str, cuerpo: dict) -> str:
    """Asercion post-ejecucion: el lote enviado al webhook debe existir en la base (no basta con que haya tablas)."""
    from src.storage.azure_db import _sesion, _sql

    exigir(cuerpo.get("persistencia_ok") is True,
           "La respuesta del webhook confirma persistencia_ok=true",
           f"El webhook NO persistio en la base: {cuerpo.get('base_de_datos')}")
    ids = [a["id"] for a in (cuerpo["paquete"].get("analisis_por_interaccion") or [])]
    exigir(bool(ids), f"El paquete trae {len(ids)} analisis de interaccion para guardar",
           "El paquete no trae analisis por interaccion: no hay nada que persistir")
    with _sesion() as conn:
        cur = conn.cursor()
        cur.execute(_sql(conn, "SELECT COUNT(*) FROM communitylab_paquetes WHERE periodo_referencia = ?"), (periodo,))
        paquetes = cur.fetchone()[0]
        marcas = ",".join(["?"] * len(ids))
        cur.execute(_sql(conn, f"SELECT COUNT(*) FROM communitylab_interacciones WHERE id IN ({marcas})"), tuple(ids))
        interacciones = cur.fetchone()[0]
    exigir(paquetes >= 1, f"Fila del paquete en la base (periodo {periodo}): {paquetes}",
           f"Persistencia omitida: 0 filas en communitylab_paquetes para el periodo {periodo}")
    exigir(interacciones == len(ids), f"Interacciones en la base: {interacciones}/{len(ids)}",
           f"Persistencia incompleta: {interacciones} de {len(ids)} interacciones en communitylab_interacciones")
    return f"{paquetes} paquete(s) y {interacciones} interaccion(es) en la base"


def _cliente() -> httpx.Client:
    return httpx.Client(timeout=180, follow_redirects=True)


def paso_api(ctx: Contexto) -> str:
    with _cliente() as http:
        r = http.get(f"{ctx.url_api}/health")
        exigir(r.status_code == 200, f"GET /health -> 200 {r.json()}", f"/health devolvio {r.status_code}")
        r = http.get(f"{ctx.url_api}/")
        exigir(r.status_code == 200, "GET / -> 200 (pagina de inicio)", f"/ devolvio {r.status_code}")
        r = http.get(f"{ctx.url_api}/docs")
        exigir(r.status_code == 200, "GET /docs -> 200 (Swagger)", f"/docs devolvio {r.status_code}")
    return ctx.url_api


def _payload_webhook() -> dict:
    sufijo = uuid.uuid4().hex[:8]
    return {
        "origen_comunidad": "Verificacion_Completa",
        "periodo_referencia": f"verificacion-{datetime.now():%Y%m%d-%H%M%S}-{sufijo}",
        "interacciones": [
            {"autor": "Sofia Torres", "canal": "#logros", "tipo": "testimonio",
             "texto": "Gracias a los proyectos de la comunidad consegui mi primer empleo como desarrolladora backend. "
                      f"La mentoria fue clave. ({sufijo})"},
            {"autor": "Andres Vega", "canal": "#dudas", "tipo": "pregunta_tecnica",
             "texto": "Como guardo el estado de un flujo de LangGraph para retomarlo tras un error temporal?"},
            {"autor": "Vacio", "canal": "#general", "tipo": "sin_clasificar", "texto": "   "},
        ],
    }


def paso_webhook(ctx: Contexto) -> str:
    url = f"{ctx.url_api}/api/webhooks/linkedin"
    with _cliente() as http:
        r = http.post(url, json=_payload_webhook(), headers={"X-Webhook-Secret": "secreto-incorrecto"})
        exigir(r.status_code == 401, "Secreto incorrecto -> 401 (seguridad del webhook)",
               f"Se esperaba 401 y llego {r.status_code}")

        payload = _payload_webhook()
        headers = {"X-Webhook-Secret": ctx.webhook_secret or ""}
        info("Enviando un lote real al webhook (el LLM lo procesa en la nube)...")
        inicio = time.perf_counter()
        r = http.post(url, json=payload, headers=headers)
        exigir(r.status_code == 200, f"Lote procesado en {time.perf_counter() - inicio:.1f} s (HTTP 200)",
               f"El webhook devolvio {r.status_code}: {r.text[:200]}")
        cuerpo = r.json()
        exigir(cuerpo.get("status") == "procesado" and cuerpo.get("duplicado") is False,
               f"Recibidos={cuerpo['registros_recibidos']} · Rechazados={cuerpo['registros_rechazados']}",
               f"Respuesta inesperada: {str(cuerpo)[:200]}")
        blob = (cuerpo["paquete"].get("almacenamiento_azure") or {})
        exigir(blob.get("status") == "guardado_con_exito", "Paquete guardado en Blob Storage desde la nube",
               f"Blob desde la nube: {blob}")
        filas = _exigir_filas_del_lote(payload["periodo_referencia"], cuerpo)

        t0 = time.perf_counter()
        r2 = http.post(url, json=payload, headers=headers)
        exigir(r2.status_code == 200 and r2.json().get("duplicado") is True,
               f"Reenvio identico -> duplicado=true en {time.perf_counter() - t0:.2f} s (idempotencia)",
               f"El reenvio no fue detectado como duplicado: {r2.status_code}")
    return f"401 + procesado + {filas} + idempotencia"


def paso_panel(ctx: Contexto) -> str:
    with _cliente() as http:
        r = http.get(ctx.url_panel)
        exigir(r.status_code == 200, f"Panel Streamlit responde 200: {ctx.url_panel}",
               f"El panel devolvio {r.status_code}")
        r = http.get(f"{ctx.url_panel}/_stcore/health")
        exigir(r.status_code == 200 and r.text.strip() == "ok", "Salud interna de Streamlit: ok",
               f"/_stcore/health -> {r.status_code} {r.text[:50]}")
    info("El login del panel se prueba con pytest (tests/test_panel.py) y a mano en OBS.")
    return ctx.url_panel


def paso_agente(ctx: Contexto) -> str:
    from src.graph.foundry_agent import consultar_agente

    info("Consultando al agente helpful-agent-g16y9rzhd8 de Azure AI Foundry...")
    respuesta = consultar_agente("Presentate en una sola frase en espanol.")
    exigir(bool(respuesta and respuesta.strip()), f"Respuesta: «{respuesta.strip()[:120]}»",
           "El agente respondio vacio")
    return "agente responde"


# ---------------------------------------------------------------------------- ejecucion
def main() -> int:
    parser = argparse.ArgumentParser(description="Verificacion completa de CommunityLab")
    parser.add_argument("--local", action="store_true", help="Usar API (8000) y panel (8501) locales")
    parser.add_argument("--url-api", help="URL base de la API")
    parser.add_argument("--url-panel", help="URL base del panel")
    parser.add_argument("--pausa", type=float, default=1.5, help="Segundos de pausa entre pasos (para grabar)")
    parser.add_argument("--rapido", action="store_true", help="Omite pytest y la llamada real al LLM")
    parser.add_argument("--con-agente", action="store_true", help="Incluye la consulta al agente de Foundry")
    parser.add_argument("--abrir-panel", action="store_true", help="Abre el panel en el navegador al terminar")
    parser.add_argument("--reporte", default=str(RAIZ / "data" / "reporte_verificacion.json"))
    args = parser.parse_args()

    ctx = Contexto(
        args=args,
        url_api=(args.url_api or ("http://localhost:8000" if args.local else URL_API_AZURE)).rstrip("/"),
        url_panel=(args.url_panel or ("http://localhost:8501" if args.local else URL_PANEL_AZURE)).rstrip("/"),
    )

    if not ctx.url_api or not ctx.url_panel:
        print("Faltan las URL de la API y del panel. Define COMMUNITYLAB_API_URL y COMMUNITYLAB_PANEL_URL "
              "en tu .env, pasa --url-api y --url-panel, o usa --local.")
        return 2

    pasos = [
        ("Secretos en Azure Key Vault", paso_secretos, False),
        ("Suite de pruebas automatizadas (pytest)", paso_pytest, args.rapido),
        ("Ingesta y validacion de datos (Pydantic)", paso_ingesta, False),
        ("Pipeline LangGraph con Azure OpenAI (gpt-5-mini)", paso_pipeline, args.rapido),
        ("Azure Blob Storage (guardado y lectura de verificacion)", paso_blob, args.rapido),
        ("Base de datos (PostgreSQL en Azure)", paso_base_datos, False),
        ("API desplegada: health, inicio y Swagger", paso_api, False),
        ("Webhook de n8n: seguridad, procesamiento e idempotencia", paso_webhook, args.rapido),
        ("Panel Streamlit desplegado", paso_panel, False),
        ("Agente de Azure AI Foundry", paso_agente, not args.con_agente),
    ]

    print(f"\n{NEGRITA}{AZUL}{linea('█')}\n  COMMUNITYLAB · VERIFICACION COMPLETA DEL PROYECTO\n"
          f"  {datetime.now():%d/%m/%Y %H:%M:%S}\n{linea('█')}{FIN}")
    print(f"  API   : {ctx.url_api}\n  Panel : {ctx.url_panel}")

    total = len(pasos)
    for numero, (titulo, funcion, omitir) in enumerate(pasos, start=1):
        imprimir_titulo(numero, total, titulo)
        if omitir:
            aviso("Omitido por las opciones elegidas")
            ctx.resultados.append(Resultado(titulo, "OMITIDO", "omitido por opciones"))
            continue
        inicio = time.perf_counter()
        try:
            detalle = funcion(ctx)
            ctx.resultados.append(Resultado(titulo, "OK", detalle, time.perf_counter() - inicio))
        except Exception as error:  # noqa: BLE001 - se informa y se sigue con el resto
            mensaje = str(error) if isinstance(error, Fallo) else f"{type(error).__name__}: {error}"
            print(f"  {ROJO}✘ {mensaje[:300]}{FIN}")
            ctx.resultados.append(Resultado(titulo, "FALLO", mensaje[:300], time.perf_counter() - inicio))
        time.sleep(max(args.pausa, 0))

    # ----------------------------------------------------------------- resumen
    print(f"\n{NEGRITA}{linea('█')}\n  RESUMEN\n{linea('█')}{FIN}")
    colores = {"OK": VERDE, "FALLO": ROJO, "OMITIDO": AMARILLO}
    for i, r in enumerate(ctx.resultados, start=1):
        marca = {"OK": "✔", "FALLO": "✘", "OMITIDO": "–"}[r.estado]
        print(f"  {colores[r.estado]}{marca} {i:>2}. {r.nombre:<58} {r.estado:<8}{FIN} {GRIS}{r.segundos:5.1f}s{FIN}")

    n_ok = sum(r.estado == "OK" for r in ctx.resultados)
    n_fallo = sum(r.estado == "FALLO" for r in ctx.resultados)
    n_omit = sum(r.estado == "OMITIDO" for r in ctx.resultados)
    color = VERDE if n_fallo == 0 else ROJO
    veredicto = "TODO FUNCIONA CORRECTAMENTE" if n_fallo == 0 else f"{n_fallo} COMPROBACION(ES) FALLARON"
    print(f"\n  {color}{NEGRITA}{veredicto}{FIN}  ({n_ok} OK · {n_fallo} fallo · {n_omit} omitidas)\n")

    try:
        ruta = Path(args.reporte)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps({
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "api": ctx.url_api, "panel": ctx.url_panel,
            "resultados": [r.__dict__ for r in ctx.resultados],
            "ok": n_fallo == 0,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        info(f"Reporte guardado en {ruta}")
    except OSError as error:
        aviso(f"No se pudo guardar el reporte: {error}")

    if args.abrir_panel:
        info("Abriendo el panel en el navegador para continuar la demo en OBS...")
        webbrowser.open(ctx.url_panel)
    return 1 if n_fallo else 0


if __name__ == "__main__":
    sys.exit(main())
