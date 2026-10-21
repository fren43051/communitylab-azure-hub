"""
Logging estructurado en JSON con redaccion automatica de datos sensibles (PII y secretos).
Cada linea es un objeto JSON, facil de consultar en Log Analytics de Azure Container Apps.
"""
from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

_PATRONES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [REDACTED]"),
    (re.compile(r"(?i)(AccountKey|SharedAccessSignature|sig|password|pwd)=[^;&\s]+"), r"\1=[REDACTED]"),
    (re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)"), "[TELEFONO]"),
]
_CLAVES_SENSIBLES = ("secret", "password", "token", "key", "authorization", "connection", "cadena")


def sanitizar(valor: Any) -> Any:
    """Redacta emails, telefonos y credenciales en cualquier estructura serializable."""
    if isinstance(valor, str):
        for patron, reemplazo in _PATRONES:
            valor = patron.sub(reemplazo, valor)
        return valor
    if isinstance(valor, dict):
        return {
            k: "[REDACTED]" if any(s in str(k).lower() for s in _CLAVES_SENSIBLES) else sanitizar(v)
            for k, v in valor.items()
        }
    if isinstance(valor, (list, tuple)):
        return [sanitizar(v) for v in valor]
    return valor


class FormatoJSON(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entrada: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": sanitizar(record.getMessage()),
        }
        extra = getattr(record, "datos", None)
        if extra:
            entrada.update(sanitizar(extra))
        if record.exc_info:
            entrada["excepcion"] = sanitizar(self.formatException(record.exc_info))
        return json.dumps(entrada, ensure_ascii=False, default=str)


def obtener_logger(nombre: str = "communitylab") -> logging.Logger:
    logger = logging.getLogger(nombre)
    if not any(isinstance(h.formatter, FormatoJSON) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(FormatoJSON())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def log_evento(logger: logging.Logger, mensaje: str, **datos: Any) -> None:
    logger.info(mensaje, extra={"datos": datos})
