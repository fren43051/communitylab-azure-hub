"""
Adaptador de frontera: homologa el JSON plano de origen (n8n, jurado, formularios)
al formato interno de admision sin tumbar el lote por campos opcionales ausentes.

- Asigna ids deterministas (msg_001_<hash>) cuando faltan: derivan de la huella del lote y del contenido,
  asi un reintento reproduce los mismos ids (idempotente) y dos lotes distintos no se sobrescriben.
- Completa metadata_origen (plataforma inferida del origen, fecha UTC, id autogenerado).
- Degrada un `tipo` desconocido a "otro" en lugar de rechazar el lote entero.
- Genera `request_id` si el emisor no lo envia.
No muta el payload recibido.
"""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from src.ingestion.models import TipoInteraccion

TIPOS_VALIDOS: set[str] = set(TipoInteraccion.__args__)  # type: ignore[attr-defined]


def inferir_plataforma(origen_comunidad: str | None) -> str:
    origen = (origen_comunidad or "").strip()
    if not origen:
        return "desconocida"
    return origen.split("_")[0] if "_" in origen else origen


def _canonico(valor: Any) -> str:
    return json.dumps(valor, sort_keys=True, ensure_ascii=False, default=str)


def hash_payload(payload: dict[str, Any]) -> str:
    """
    SHA-256 estable del contenido: independiente del orden de claves y del orden de `interacciones`.
    Un reintento que reordene las interacciones sigue siendo el mismo lote (el orden no tiene significado
    de negocio). Se conserva el orden de las demas listas.
    """
    if isinstance(payload, dict) and isinstance(payload.get("interacciones"), list):
        payload = {**payload, "interacciones": sorted(payload["interacciones"], key=_canonico)}
    return hashlib.sha256(_canonico(payload).encode("utf-8")).hexdigest()


def _id_autogenerado(huella_lote: str, posicion: int, item: dict[str, Any]) -> str:
    """Id estable por (lote, posicion, autor, texto): no colisiona entre lotes y se repite en reintentos."""
    autor = _primero(item, "autor", "authorName", "author") or ""
    texto = _primero(item, "texto", "comment", "text", "message") or ""
    base = f"{huella_lote}|{posicion}|{autor}|{texto}"
    return f"msg_{posicion:03d}_{hashlib.sha256(base.encode('utf-8')).hexdigest()[:10]}"


def normalizar_entrada(datos: Any) -> dict[str, Any]:
    """
    Acepta los formatos que puede subir una persona y devuelve un dict de lote:
    - objeto de lote (`origen_comunidad`, `periodo_referencia`, `interacciones`),
    - lista de interacciones,
    - lista de casos etiquetados `{"input": {...}, "expected_*": ...}` (dataset de validacion).
    Si faltan origen o periodo se infieren de la primera interaccion.
    """
    if isinstance(datos, dict):
        return datos
    if not isinstance(datos, list):
        raise ValueError("El JSON debe ser un objeto de lote o una lista de interacciones")

    interacciones = [
        caso["input"] if isinstance(caso, dict) and isinstance(caso.get("input"), dict) else caso
        for caso in datos
    ]
    primera = next((i for i in interacciones if isinstance(i, dict)), {})
    meta = primera.get("metadata_origen") if isinstance(primera.get("metadata_origen"), dict) else {}
    fecha = str(meta.get("fecha") or primera.get("createdAt") or "")[:10]
    es_linkedin = "authorName" in primera or "comment" in primera
    return {
        "origen_comunidad": meta.get("plataforma") or ("linkedin" if es_linkedin else "Desconocido"),
        "periodo_referencia": fecha or "Sin_Periodo",
        "interacciones": interacciones,
    }


def _primero(item: dict[str, Any], *claves: str) -> Any:
    """Devuelve el primer valor no vacio entre los alias de un campo."""
    for clave in claves:
        valor = item.get(clave)
        if valor not in (None, ""):
            return valor
    return None


def adaptar_payload(payload_crudo: dict[str, Any]) -> dict[str, Any]:
    """Devuelve una copia del payload lista para `LoteInteraccionesCrudo`."""
    payload = copy.deepcopy(payload_crudo)
    origen = payload.get("origen_comunidad") or "Desconocido"
    plataforma = inferir_plataforma(origen)
    fecha_iso = datetime.now(timezone.utc).isoformat()
    # Huella estable del lote: el request_id del emisor o, si no hay, el hash del contenido recibido
    # (nunca el uuid que se genera mas abajo, porque cambiaria en cada reintento).
    huella_lote = str(payload.get("request_id") or hash_payload(payload_crudo))

    interacciones = []
    for posicion, item in enumerate(payload.get("interacciones") or [], start=1):
        if not isinstance(item, dict):
            interacciones.append(item)  # se rechazara en la validacion de Pydantic
            continue
        # Acepta tambien el formato de eventos de LinkedIn/n8n (authorName, comment, createdAt).
        id_msg = str(item.get("id") or _id_autogenerado(huella_lote, posicion, item))
        tipo = item.get("tipo") or "sin_clasificar"
        if tipo not in TIPOS_VALIDOS:
            tipo = "otro"
        meta = item.get("metadata_origen") if isinstance(item.get("metadata_origen"), dict) else {}
        interacciones.append({
            "id": id_msg,
            "autor": _primero(item, "autor", "authorName", "author") or "Anonimo",
            "canal": item.get("canal") or "sin_canal",
            "tipo": tipo,
            "texto": _primero(item, "texto", "comment", "text", "message") or "",
            "metadata_origen": {
                "plataforma": meta.get("plataforma") or plataforma,
                "identificador_original": meta.get("identificador_original") or f"autogenerado_{id_msg}",
                "fecha": meta.get("fecha") or _primero(item, "createdAt", "fecha") or fecha_iso,
            },
        })

    return {
        "schema_version": payload.get("schema_version") or "1.0.0",
        "request_id": payload.get("request_id") or f"req_{uuid.uuid4().hex[:12]}",
        "origen_comunidad": origen,
        "periodo_referencia": payload.get("periodo_referencia") or "Sin_Periodo",
        "interacciones": interacciones,
    }
