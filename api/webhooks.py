"""
Endpoint webhook que recibe lotes de interacciones (ej. desde n8n / LinkedIn)
y los procesa a traves del pipeline existente de CommunityLab, reutilizando
los modelos, validador y grafo ya construidos sin modificarlos.
"""
import hmac
import os
import threading
import time
from collections import OrderedDict, deque
from datetime import datetime, timezone

from dotenv import load_dotenv
from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import ValidationError

from src.config.logging_utils import log_evento, obtener_logger
from src.config.observabilidad import config_traza
from src.config.secrets import obtener_secreto
from src.graph.build_graph import construir_grafo
from src.ingestion.adaptador import adaptar_payload, hash_payload
from src.ingestion.models import LoteInteraccionesCrudo
from src.ingestion.validador import validar_lote_crudo
from src.storage.azure_db import buscar_respuesta_idempotente, guardar_respuesta_idempotente

load_dotenv()

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])
GRAFO = construir_grafo()
LOGGER = obtener_logger("communitylab.webhook")

# Idempotencia: respuestas por hash SHA-256 del lote (n8n reintenta ante timeouts). La fuente compartida
# entre replicas es la base de datos; esta cache en memoria es el primer nivel y el respaldo si la base falla.
_MAX_IDEMPOTENCIA = 200
_RESPUESTAS: "OrderedDict[str, dict]" = OrderedDict()
_CANDADO = threading.Lock()


# Limite de peticiones por cliente (ventana deslizante de 60 s, en memoria de cada replica).
# WEBHOOK_RATE_LIMIT_POR_MIN=0 lo desactiva. Cada lote cuesta una llamada al LLM, por eso se limita.
_VENTANA_SEGUNDOS = 60
_MAX_CLIENTES_RASTREADOS = 1000
_PETICIONES: "OrderedDict[str, deque]" = OrderedDict()
_CANDADO_LIMITE = threading.Lock()


def _ip_cliente(request: Request) -> str:
    reenviado = request.headers.get("x-forwarded-for", "")
    if reenviado:
        return reenviado.split(",")[0].strip()
    return request.client.host if request.client else "desconocido"


def limitar_peticiones(request: Request) -> None:
    try:
        maximo = int(os.getenv("WEBHOOK_RATE_LIMIT_POR_MIN", "60"))
    except ValueError:
        maximo = 60
    if maximo <= 0:
        return

    cliente = _ip_cliente(request)
    ahora = time.monotonic()
    with _CANDADO_LIMITE:
        marcas = _PETICIONES.setdefault(cliente, deque())
        _PETICIONES.move_to_end(cliente)
        while marcas and ahora - marcas[0] >= _VENTANA_SEGUNDOS:
            marcas.popleft()
        if len(marcas) >= maximo:
            espera = max(1, int(_VENTANA_SEGUNDOS - (ahora - marcas[0])) + 1)
            log_evento(LOGGER, "peticion rechazada por limite de frecuencia", cliente=cliente)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Demasiadas peticiones, intenta de nuevo en unos segundos",
                headers={"Retry-After": str(espera)},
            )
        marcas.append(ahora)
        while len(_PETICIONES) > _MAX_CLIENTES_RASTREADOS:
            _PETICIONES.popitem(last=False)


def _recordar_en_memoria(huella: str, respuesta: dict) -> None:
    with _CANDADO:
        _RESPUESTAS[huella] = respuesta
        _RESPUESTAS.move_to_end(huella)
        while len(_RESPUESTAS) > _MAX_IDEMPOTENCIA:
            _RESPUESTAS.popitem(last=False)


def _buscar_respuesta(huella: str) -> dict | None:
    with _CANDADO:
        respuesta = _RESPUESTAS.get(huella)
        if respuesta is not None:
            _RESPUESTAS.move_to_end(huella)
            return respuesta
    respuesta = buscar_respuesta_idempotente(huella)
    if respuesta is not None:
        _recordar_en_memoria(huella, respuesta)
    return respuesta


def _guardar_respuesta(huella: str, respuesta: dict) -> None:
    _recordar_en_memoria(huella, respuesta)
    guardar_respuesta_idempotente(huella, respuesta)


def validar_secreto_webhook(x_webhook_secret: str | None) -> None:
    secreto_configurado = obtener_secreto("WEBHOOK_SECRET")

    if not secreto_configurado:
        raise RuntimeError(
            "WEBHOOK_SECRET no está configurado (ni en Azure Key Vault ni en las variables de entorno)"
        )

    if not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, secreto_configurado):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Secreto de webhook invalido",
        )


@router.get("/linkedin/health")
def comprobar_estado_webhook() -> dict:
    return {
        "status": "ok",
        "service": "communitylab",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/linkedin")
def recibir_datos_linkedin(
    payload: dict,
    request: Request,
    x_webhook_secret: str | None = Header(default=None),
) -> dict:
    limitar_peticiones(request)
    validar_secreto_webhook(x_webhook_secret)

    huella = hash_payload(payload)
    previa = _buscar_respuesta(huella)
    if previa is not None:
        log_evento(LOGGER, "lote duplicado, se devuelve la respuesta previa", huella=huella[:12])
        return {**previa, "duplicado": True}

    try:
        lote_crudo = LoteInteraccionesCrudo.model_validate(adaptar_payload(payload))
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=error.errors(),
        ) from error

    limite_items = int(os.getenv("WEBHOOK_MAX_ITEMS", "100"))

    if len(lote_crudo.interacciones) > limite_items:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"El lote no puede superar {limite_items} interacciones",
        )

    lote_validado, rechazados = validar_lote_crudo(lote_crudo)

    if not lote_validado.interacciones:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"mensaje": "No hay interacciones validas para procesar", "rechazados": rechazados},
        )

    estado_inicial = {
        "lote": lote_validado,
        "rechazados": rechazados,
        "analisis": [],
        "activos_generados": [],
        "paquete_final": None,
        "storage_resultado": None,
    }

    try:
        resultado = GRAFO.invoke(estado_inicial, config=config_traza(
            "webhook-linkedin", lote_crudo.periodo_referencia, origen=lote_crudo.origen_comunidad,
            autores=[i.autor for i in lote_crudo.interacciones],
        ))
    except Exception as error:
        log_evento(LOGGER, "fallo el procesamiento del lote", huella=huella[:12], error=str(error)[:300])
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No se pudo procesar el lote recibido",
        ) from error

    paquete_final = resultado["paquete_final"]
    resultado_db = resultado.get("db_resultado") or {}
    persistido = resultado_db.get("status") == "guardado_en_db"

    respuesta = {
        "status": "procesado",
        "request_id": lote_crudo.request_id,
        "huella": huella,
        "duplicado": False,
        "origen_comunidad": lote_crudo.origen_comunidad,
        "periodo_referencia": lote_crudo.periodo_referencia,
        "registros_recibidos": len(lote_crudo.interacciones),
        "registros_rechazados": len(rechazados),
        "persistencia_ok": persistido,
        "base_de_datos": resultado.get("db_resultado"),
        "paquete": paquete_final.model_dump(mode="json"),
    }
    if persistido:
        _guardar_respuesta(huella, respuesta)
    else:
        # Sin cachear: el reintento de n8n vuelve a procesar y a intentar guardar, en vez de quedar
        # marcado como duplicado sin que el lote exista en la base.
        log_evento(
            LOGGER, "lote procesado SIN persistir en la base de datos", huella=huella[:12],
            estado_db=resultado_db.get("status"), detalle=resultado_db.get("detalle_error"),
        )
    log_evento(
        LOGGER, "lote procesado", request_id=lote_crudo.request_id, huella=huella[:12],
        recibidos=len(lote_crudo.interacciones), rechazados=len(rechazados),
    )
    return respuesta
