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

    with _sesion() as conn:
        cur = conn.cursor()
        cur.execute(ddl_interacciones)
        cur.execute(ddl_paquetes)
        conn.commit()
        logger.info("Tablas inicializadas exitosamente en la base de datos.")


def guardar_interacciones(interacciones: list) -> int:
    """Inserta o actualiza un lote de interacciones en la base de datos."""
    if not interacciones:
        return 0

    inicializar_tablas()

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
        data = item.model_dump() if hasattr(item, "model_dump") else dict(item)
        filas.append((
            str(data.get("id")),
            str(data.get("autor") or ""),
            str(data.get("canal") or ""),
            str(data.get("tipo") or ""),
            str(data.get("texto") or ""),
            str(data.get("sentimiento") or ""),
            float(data.get("puntuacion_relevancia") or 0.0),
            json.dumps(data, ensure_ascii=False),
        ))

    with _sesion() as conn:
        cur = conn.cursor()
        cur.executemany(_sql(conn, sql), filas)
        conn.commit()
        return len(filas)


def guardar_paquete_distribucion(paquete, periodo_referencia: str) -> dict[str, Any]:
    """Guarda un paquete generado y su estado de revisión en la base de datos."""
    inicializar_tablas()

    data = paquete.model_dump() if hasattr(paquete, "model_dump") else paquete
    resumen = data.get("resumen_comunidad", {})
    control = data.get("control_revision_humana", {})

    id_paquete = f"{periodo_referencia}-{control.get('numero_revision', 1)}"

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
        resumen.get("origen_comunidad", "comunidad"),
        int(resumen.get("total_interacciones_procesadas", 0)),
        int(resumen.get("registros_validos", 0)),
        int(resumen.get("registros_rechazados", 0)),
        str(resumen.get("sentimiento_predominante", "neutral")),
        str(control.get("estado_decision", "pendiente")),
        str(control.get("revisor") or ""),
        str(control.get("fecha_decision") or ""),
        str(control.get("comentarios") or ""),
        json.dumps(data, ensure_ascii=False, indent=2),
    )

    with _sesion() as conn:
        cur = conn.cursor()
        cur.execute(_sql(conn, sql), params)
        conn.commit()

    return {
        "status": "guardado_en_db",
        "id_paquete": id_paquete,
        "base_de_datos": "Azure CommunityLab Database",
    }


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
