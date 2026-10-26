"""
Conector y operaciones de persistencia relacional para CommunityLab en Azure.

Soporta:
  1. Base de datos SQLite local (`data/communitylab.db`) por defecto o en modo offline/tests.
  2. Base de datos Azure (PostgreSQL / Azure SQL) cuando se configure `DB_CONNECTION_STRING`
     en Azure Key Vault o en el archivo de entorno.

Mantiene las dos tablas operativas:
  - `communitylab_interacciones`: trazabilidad por registro individual
  - `communitylab_paquetes`: paquetes finales curados y control de revisión humana
"""
import json
import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from src.config.secrets import obtener_secreto

logger = logging.getLogger(__name__)

DB_PATH = Path("data/communitylab.db")


def obtener_conexion_db():
    """
    Establece conexión a la base de datos.
    Si existe DB_CONNECTION_STRING se conecta al servicio Azure; de lo contrario
    utiliza SQLite local para desarrollo ágil y pruebas automáticas.
    """
    conn_str = obtener_secreto("DB_CONNECTION_STRING")
    if conn_str and conn_str.startswith("postgresql"):
        try:
            import psycopg2
        except ImportError:
            logger.warning("psycopg2 no instalado. Utilizando base de datos SQLite.")
        else:
            # Si PostgreSQL esta configurado pero falla, el error se propaga (no se oculta con SQLite).
            return psycopg2.connect(conn_str)

    # Conexión local SQLite por defecto
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _es_sqlite(conn) -> bool:
    return isinstance(conn, sqlite3.Connection)


def _sql(conn, sentencia: str) -> str:
    """Adapta los marcadores de parametro: SQLite usa `?`, PostgreSQL (psycopg2) usa `%s`."""
    return sentencia if _es_sqlite(conn) else sentencia.replace("?", "%s")


@contextmanager
def _sesion():
    """Abre una conexion, confirma/revierte la transaccion y siempre la cierra."""
    conn = obtener_conexion_db()
    try:
        with conn as activa:
            yield activa
    finally:
        conn.close()


def inicializar_tablas() -> None:
    """Crea las tablas operativas si no existen."""
    ddl_interacciones = """
    CREATE TABLE IF NOT EXISTS communitylab_interacciones (
        id VARCHAR(100) PRIMARY KEY,
        autor VARCHAR(255),
        canal VARCHAR(100),
        tipo VARCHAR(100),
        texto TEXT,
        sentimiento VARCHAR(50),
        puntuacion_relevancia REAL,
        fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        datos_json TEXT
    );
    """

    ddl_paquetes = """
    CREATE TABLE IF NOT EXISTS communitylab_paquetes (
        id VARCHAR(100) PRIMARY KEY,
        periodo_referencia VARCHAR(50),
        origen_comunidad VARCHAR(100),
        total_procesadas INTEGER,
        validas INTEGER,
        rechazadas INTEGER,
        sentimiento_predominante VARCHAR(50),
        estado_revision VARCHAR(50),
        revisor VARCHAR(255),
        fecha_decision VARCHAR(50),
        comentarios TEXT,
        paquete_json TEXT,
        fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """

    ddl_idempotencia = """
    CREATE TABLE IF NOT EXISTS communitylab_idempotencia (
        huella VARCHAR(64) PRIMARY KEY,
        respuesta_json TEXT,
        creado_epoch BIGINT
    );
    """

    with _sesion() as conn:
        cur = conn.cursor()
        cur.execute(ddl_interacciones)
        cur.execute(ddl_paquetes)
        cur.execute(ddl_idempotencia)
        conn.commit()
        logger.info("Tablas inicializadas exitosamente en la base de datos.")


def _upsert_interacciones(conn, interacciones: list) -> int:
    """Upsert de interacciones sobre una conexion abierta; la transaccion la confirma quien la abrio."""
    if not interacciones:
        return 0

    sql = """
    INSERT INTO communitylab_interacciones (
        id, autor, canal, tipo, texto, sentimiento, puntuacion_relevancia, datos_json
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(id) DO UPDATE SET
        autor=excluded.autor,
        canal=excluded.canal,
        tipo=excluded.tipo,
        texto=excluded.texto,
        sentimiento=excluded.sentimiento,
        puntuacion_relevancia=excluded.puntuacion_relevancia,
        datos_json=excluded.datos_json
    """

    filas = []
    for item in interacciones:
        data = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
        puntuacion = data.get("puntuacion_relevancia") or 0.0
        if isinstance(puntuacion, dict):
            puntuacion = puntuacion.get("total", 0.0)
        filas.append((
            str(data.get("id"))[:100],
            str(data.get("autor") or "")[:255],
            str(data.get("canal") or "")[:100],
            str(data.get("tipo") or "")[:100],
            str(data.get("texto") or ""),
            str(data.get("sentimiento") or "")[:50],
            float(puntuacion),
            json.dumps(data, ensure_ascii=False, default=str),
        ))

    cur = conn.cursor()
    cur.executemany(_sql(conn, sql), filas)
    return len(filas)


def guardar_interacciones(interacciones: list) -> int:
    """Inserta o actualiza un lote de interacciones en la base de datos."""
    if not interacciones:
        return 0
    inicializar_tablas()
    with _sesion() as conn:
        guardadas = _upsert_interacciones(conn, interacciones)
        conn.commit()
        return guardadas


def _id_paquete(data: dict, periodo_referencia: str) -> str:
    """
    Id estable por lote: periodo + instante de generacion. Asi dos lotes del mismo periodo no se pisan
    y la decision humana actualiza la misma fila que el borrador. Sin fecha usa el numero de revision.
    """
    fecha = str(data.get("fecha_generacion") or "")
    huella = "".join(c for c in fecha[:19] if c.isdigit())
    if huella:
        return f"{periodo_referencia}-{huella}"[:100]
    control = data.get("control_revision_humana", {})
    return f"{periodo_referencia}-{control.get('numero_revision', 1)}"[:100]


def _upsert_paquete(
    conn, paquete, periodo_referencia: str, origen_comunidad: str | None = None,
) -> dict[str, Any]:
    """Upsert del paquete sobre una conexion abierta; la transaccion la confirma quien la abrio."""
    data = paquete.model_dump(mode="json") if hasattr(paquete, "model_dump") else paquete
    resumen = data.get("resumen_comunidad", {})
    control = data.get("control_revision_humana", {})

    id_paquete = _id_paquete(data, periodo_referencia)

    sql = """
    INSERT INTO communitylab_paquetes (
        id, periodo_referencia, origen_comunidad, total_procesadas,
        validas, rechazadas, sentimiento_predominante, estado_revision,
        revisor, fecha_decision, comentarios, paquete_json
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(id) DO UPDATE SET
        estado_revision=excluded.estado_revision,
        revisor=excluded.revisor,
        fecha_decision=excluded.fecha_decision,
        comentarios=excluded.comentarios,
        paquete_json=excluded.paquete_json
    """

    params = (
        id_paquete,
        periodo_referencia,
        (origen_comunidad or resumen.get("origen_comunidad") or "comunidad")[:100],
        int(resumen.get("total_interacciones_procesadas", 0)),
        int(resumen.get("registros_validos", 0)),
        int(resumen.get("registros_rechazados", 0)),
        str(resumen.get("sentimiento_predominante", "neutral")),
        str(control.get("estado_decision", "pendiente")),
        str(control.get("revisor") or ""),
        str(control.get("fecha_decision") or ""),
        str(control.get("comentarios") or ""),
        json.dumps(data, ensure_ascii=False, indent=2, default=str),
    )

    cur = conn.cursor()
    cur.execute(_sql(conn, sql), params)

    return {
        "status": "guardado_en_db",
        "id_paquete": id_paquete,
        "base_de_datos": "Azure CommunityLab Database",
    }


def guardar_paquete_distribucion(
    paquete, periodo_referencia: str, origen_comunidad: str | None = None,
) -> dict[str, Any]:
    """Guarda un paquete generado y su estado de revisión en la base de datos."""
    inicializar_tablas()
    with _sesion() as conn:
        resultado = _upsert_paquete(conn, paquete, periodo_referencia, origen_comunidad)
        conn.commit()
        return resultado


def persistir_en_db(
    paquete, periodo_referencia: str, origen_comunidad: str | None = None, con_interacciones: bool = True,
) -> dict[str, Any]:
    """
    Guarda el paquete (y opcionalmente el analisis de cada interaccion) sin lanzar excepciones:
    si la base falla, el procesamiento no se pierde (el paquete ya esta en Blob Storage) y el error
    queda en el log y en el resultado devuelto. Todo va en UNA transaccion: se guarda completo o
    no se guarda nada, asi un reintento nunca encuentra un lote a medias.
    """
    try:
        inicializar_tablas()
        with _sesion() as conn:
            interacciones = 0
            if con_interacciones:
                interacciones = _upsert_interacciones(
                    conn, list(getattr(paquete, "analisis_por_interaccion", []) or []),
                )
            resultado = _upsert_paquete(conn, paquete, periodo_referencia, origen_comunidad)
            conn.commit()
        return {**resultado, "interacciones_guardadas": interacciones}
    except Exception as error:
        logger.error(f"No se pudo guardar en la base de datos: {error}")
        return {"status": "error_db", "detalle_error": str(error)[:300]}


TTL_IDEMPOTENCIA_SEGUNDOS = int(os.getenv("IDEMPOTENCIA_TTL_SEGUNDOS", str(7 * 24 * 3600)))


def buscar_respuesta_idempotente(huella: str) -> dict | None:
    """Respuesta previa de un lote (compartida entre replicas). Devuelve None si no existe o la base falla."""
    try:
        inicializar_tablas()
        minimo = int(time.time()) - TTL_IDEMPOTENCIA_SEGUNDOS
        with _sesion() as conn:
            cur = conn.cursor()
            cur.execute(
                _sql(conn, "SELECT respuesta_json FROM communitylab_idempotencia WHERE huella = ? AND creado_epoch >= ?"),
                (huella, minimo),
            )
            fila = cur.fetchone()
        return json.loads(fila[0]) if fila else None
    except Exception as error:
        logger.warning(f"No se pudo consultar la idempotencia en la base: {error}")
        return None


def guardar_respuesta_idempotente(huella: str, respuesta: dict) -> bool:
    """Guarda la respuesta de un lote para que cualquier replica detecte duplicados. Nunca lanza excepciones."""
    try:
        inicializar_tablas()
        ahora = int(time.time())
        with _sesion() as conn:
            cur = conn.cursor()
            cur.execute(
                _sql(conn, "DELETE FROM communitylab_idempotencia WHERE creado_epoch < ?"),
                (ahora - TTL_IDEMPOTENCIA_SEGUNDOS,),
            )
            cur.execute(
                _sql(conn, "INSERT INTO communitylab_idempotencia (huella, respuesta_json, creado_epoch) "
                           "VALUES (?, ?, ?) ON CONFLICT(huella) DO NOTHING"),
                (huella, json.dumps(respuesta, ensure_ascii=False, default=str), ahora),
            )
            conn.commit()
        return True
    except Exception as error:
        logger.warning(f"No se pudo guardar la idempotencia en la base: {error}")
        return False


def consultar_estadisticas_db() -> dict[str, Any]:
    """Consulta resumen de registros persistidos en la base de datos."""
    inicializar_tablas()

    with _sesion() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM communitylab_interacciones")
        total_interacciones = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM communitylab_paquetes")
        total_paquetes = cur.fetchone()[0]

        cur.execute("""
            SELECT id, periodo_referencia, estado_revision, revisor, fecha_registro
            FROM communitylab_paquetes
            ORDER BY fecha_registro DESC
            LIMIT 5
        """)
        filas_paquetes = [
            {
                "id": row[0],
                "periodo": row[1],
                "estado": row[2],
                "revisor": row[3],
                "fecha": str(row[4]),
            }
            for row in cur.fetchall()
        ]

    return {
        "total_interacciones_guardadas": total_interacciones,
        "total_paquetes_guardados": total_paquetes,
        "ultimos_paquetes": filas_paquetes,
    }
