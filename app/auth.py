"""
Login del panel CommunityLab.

Usuario y clave se leen del gestor de secretos (Azure Key Vault: `communitylab-panel-user`
y `communitylab-panel-password`; en local, variables PANEL_USER / PANEL_PASSWORD).
Si no estan configurados el panel NO se abre (falla cerrado), salvo PANEL_AUTH_DISABLED=true
para desarrollo local. Incluye comparacion en tiempo constante y bloqueo temporal por
intentos fallidos.
"""
from __future__ import annotations

import hmac
import os
import threading
import time

from src.config.logging_utils import log_evento, obtener_logger
from src.config.secrets import obtener_secreto

LOGGER = obtener_logger("communitylab.panel")

MAX_INTENTOS = 5
BLOQUEO_SEGUNDOS = 120

_candado = threading.Lock()
_fallos: dict[str, list[float]] = {}


def autenticacion_desactivada() -> bool:
    return (os.getenv("PANEL_AUTH_DISABLED") or "").strip().lower() in ("1", "true", "si", "yes")


def credenciales_configuradas() -> tuple[str, str] | None:
    usuario = obtener_secreto("PANEL_USER")
    clave = obtener_secreto("PANEL_PASSWORD")
    if usuario and clave:
        return usuario, clave
    return None


def segundos_de_bloqueo(clave_cliente: str = "global") -> int:
    """Segundos que faltan para poder reintentar (0 si no hay bloqueo)."""
    ahora = time.monotonic()
    with _candado:
        recientes = [t for t in _fallos.get(clave_cliente, []) if ahora - t < BLOQUEO_SEGUNDOS]
        _fallos[clave_cliente] = recientes
        if len(recientes) >= MAX_INTENTOS:
            return int(BLOQUEO_SEGUNDOS - (ahora - recientes[0])) + 1
    return 0


def verificar(usuario: str, clave: str, clave_cliente: str = "global") -> tuple[bool, str]:
    """Devuelve (ok, mensaje). No revela si fallo el usuario o la clave."""
    if autenticacion_desactivada():
        return True, ""
    espera = segundos_de_bloqueo(clave_cliente)
    if espera:
        return False, f"Demasiados intentos fallidos. Reintenta en {espera} s."
    try:
        esperadas = credenciales_configuradas()
    except Exception as exc:  # Key Vault no accesible
        log_evento(LOGGER, "no se pudo leer credenciales del panel", error=str(exc)[:200])
        return False, "No se pudo verificar el acceso (Key Vault no disponible)."
    if esperadas is None:
        return False, "El acceso al panel no esta configurado. Contacta al administrador."

    ok_usuario = hmac.compare_digest((usuario or "").strip().encode(), esperadas[0].encode())
    ok_clave = hmac.compare_digest((clave or "").encode(), esperadas[1].encode())
    if ok_usuario and ok_clave:
        with _candado:
            _fallos.pop(clave_cliente, None)
        log_evento(LOGGER, "inicio de sesion correcto")
        return True, ""
    with _candado:
        _fallos.setdefault(clave_cliente, []).append(time.monotonic())
    log_evento(LOGGER, "inicio de sesion fallido")
    return False, "Usuario o clave incorrectos."
