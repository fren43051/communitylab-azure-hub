"""
Adaptador de frontera: homologa el JSON plano de origen (n8n, jurado, formularios)
al formato interno de admision sin tumbar el lote por campos opcionales ausentes.

- Asigna ids secuenciales (msg_001, ...) cuando faltan.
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


def hash_payload(payload: dict[str, Any]) -> str:
    """SHA-256 estable del contenido (independiente del orden de claves)."""
    canonico = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def adaptar_payload(payload_crudo: dict[str, Any]) -> dict[str, Any]:
    """Devuelve una copia del payload lista para `LoteInteraccionesCrudo`."""
    payload = copy.deepcopy(payload_crudo)
    origen = payload.get("origen_comunidad") or "Desconocido"
    plataforma = inferir_plataforma(origen)
    fecha_iso = datetime.now(timezone.utc).isoformat()

    interacciones = []
    for posicion, item in enumerate(payload.get("interacciones") or [], start=1):
        if not isinstance(item, dict):
            interacciones.append(item)  # se rechazara en la validacion de Pydantic
            continue
        id_msg = str(item.get("id") or f"msg_{posicion:03d}")
        tipo = item.get("tipo") or "sin_clasificar"
        if tipo not in TIPOS_VALIDOS:
            tipo = "otro"
        meta = item.get("metadata_origen") if isinstance(item.get("metadata_origen"), dict) else {}
        interacciones.append({
            "id": id_msg,
            "autor": item.get("autor") or "Anonimo",
            "canal": item.get("canal") or "sin_canal",
            "tipo": tipo,
            "texto": item.get("texto") or "",
            "metadata_origen": {
                "plataforma": meta.get("plataforma") or plataforma,
                "identificador_original": meta.get("identificador_original") or f"autogenerado_{id_msg}",
                "fecha": meta.get("fecha") or fecha_iso,
            },
        })

    return {
        "schema_version": payload.get("schema_version") or "1.0.0",
        "request_id": payload.get("request_id") or f"req_{uuid.uuid4().hex[:12]}",
        "origen_comunidad": origen,
        "periodo_referencia": payload.get("periodo_referencia") or "Sin_Periodo",
        "interacciones": interacciones,
    }
