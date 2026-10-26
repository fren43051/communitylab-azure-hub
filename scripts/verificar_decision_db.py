"""
Verifica contra la base real (PostgreSQL si DB_CONNECTION_STRING esta en Key Vault) que aprobar y
rechazar actualizan la fila del paquete, y que la idempotencia compartida funciona.

Usa el mismo codigo que el panel (aplicar_decision_revision + persistir_en_db). No toca Blob Storage,
n8n ni la base de conocimiento. Las filas de prueba se borran al terminar (periodo `verif-decision`).

    python scripts/verificar_decision_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

from src.ingestion.models import (  # noqa: E402
    ActivosDistribucion, AnalisisInteraccion, HumanReviewControl, PaqueteDistribucion,
    PuntuacionRelevancia, ResumenComunidad,
)
from src.storage import azure_db  # noqa: E402
from src.storage.revision import aplicar_decision_revision  # noqa: E402

PERIODO = "verif-decision"
HUELLA = "verif-decision-huella"


def _paquete() -> PaqueteDistribucion:
    analisis = AnalisisInteraccion(
        id="verif-1", autor="Ana", canal="linkedin", tipo="feedback", texto="Excelente charla",
        sentimiento="Positivo", temas=["azure"],
        puntuacion_relevancia=PuntuacionRelevancia(evidencia_explicita=2, utilidad_comunitaria=1, claridad_contexto=1),
        motivo_seleccion="Comentario util", categoria_accion="faq_tip",
    )
    return PaqueteDistribucion(
        status="exito",
        resumen_comunidad=ResumenComunidad(
            total_interacciones_procesadas=1, registros_validos=1,
            sentimiento_predominante="Positivo", temas_principales=["azure"],
        ),
        analisis_por_interaccion=[analisis],
        activos_distribucion_generados=ActivosDistribucion(),
        control_revision_humana=HumanReviewControl(estado_decision="pendiente"),
    )


def _estado(id_paquete: str):
    with azure_db._sesion() as conn:
        cur = conn.cursor()
        cur.execute(azure_db._sql(conn, "SELECT estado_revision, revisor FROM communitylab_paquetes WHERE id = ?"),
                    (id_paquete,))
        return cur.fetchone()


def _limpiar():
    with azure_db._sesion() as conn:
        cur = conn.cursor()
        cur.execute(azure_db._sql(conn, "DELETE FROM communitylab_paquetes WHERE periodo_referencia = ?"), (PERIODO,))
        cur.execute(azure_db._sql(conn, "DELETE FROM communitylab_interacciones WHERE id = ?"), ("verif-1",))
        cur.execute(azure_db._sql(conn, "DELETE FROM communitylab_idempotencia WHERE huella = ?"), (HUELLA,))
        conn.commit()


def main() -> int:
    with azure_db._sesion() as conn:
        motor = "SQLite local" if azure_db._es_sqlite(conn) else "PostgreSQL"
    print(f"Base de datos: {motor}")
    fallos = 0
    azure_db.inicializar_tablas()
    _limpiar()
    try:
        paquete = _paquete()
        res = azure_db.persistir_en_db(paquete, PERIODO, origen_comunidad="linkedin")
        id_paquete = res.get("id_paquete")
        esperado = [("borrador", "pendiente", ""), ("aprobar", "aprobado", "curador-prueba"),
                    ("rechazar", "rechazado", "curador-prueba")]
        fila = _estado(id_paquete) if id_paquete else None
        ok = bool(fila) and fila[0] == "pendiente"
        print(f"[{'OK' if ok else 'FALLO'}] borrador guardado -> {fila[0] if fila else res}")
        fallos += not ok

        for accion, estado, revisor in esperado[1:]:
            aplicar_decision_revision(paquete, estado, revisor, f"verificacion {accion}")
            azure_db.persistir_en_db(paquete, PERIODO, con_interacciones=False)
            fila = _estado(id_paquete)
            ok = bool(fila) and fila[0] == estado and fila[1] == revisor
            print(f"[{'OK' if ok else 'FALLO'}] {accion} -> fila: {tuple(fila) if fila else None}")
            fallos += not ok

        with azure_db._sesion() as conn:
            cur = conn.cursor()
            cur.execute(azure_db._sql(conn, "SELECT COUNT(*) FROM communitylab_paquetes WHERE periodo_referencia = ?"),
                        (PERIODO,))
            filas = cur.fetchone()[0]
        ok = filas == 1
        print(f"[{'OK' if ok else 'FALLO'}] una sola fila por lote (no duplica): {filas}")
        fallos += not ok

        guardado = azure_db.guardar_respuesta_idempotente(HUELLA, {"status": "procesado"})
        leido = azure_db.buscar_respuesta_idempotente(HUELLA)
        ok = guardado and leido == {"status": "procesado"}
        print(f"[{'OK' if ok else 'FALLO'}] idempotencia compartida en la base: {leido}")
        fallos += not ok
    finally:
        _limpiar()
        print("Filas de prueba eliminadas.")
    print("RESULTADO:", "TODO OK" if not fallos else f"{fallos} fallo(s)")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
