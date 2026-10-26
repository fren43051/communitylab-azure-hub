"""
Pruebas unitarias para el conector de base de datos de CommunityLab en Azure (src/storage/azure_db.py).
Verifica la persistencia de interacciones, paquetes de distribución y métricas.
"""
import pytest
from unittest.mock import MagicMock, patch

from src.storage import azure_db


def test_guardar_interacciones_lista_vacia():
    resultado = azure_db.guardar_interacciones([])
    assert resultado == 0


def test_guardar_paquete_distribucion_mock():
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value = mock_cursor

    with patch.object(azure_db, "obtener_conexion_db", return_value=mock_conn):
        paquete_mock = {
            "resumen_comunidad": {
                "origen_comunidad": "linkedin",
                "total_interacciones_procesadas": 10,
                "registros_validos": 8,
                "registros_rechazados": 2,
                "sentimiento_predominante": "positivo",
            },
            "control_revision_humana": {
                "numero_revision": 1,
                "estado_decision": "aprobado",
                "revisor": "nelson.reyes",
                "fecha_decision": "2026-10-12",
                "comentarios": "Aprobado sin cambios",
            },
        }
        res = azure_db.guardar_paquete_distribucion(paquete_mock, periodo_referencia="2026-10-12")

        assert res["status"] == "guardado_en_db"
        assert res["id_paquete"] == "2026-10-12-1"
        assert mock_cursor.execute.called
        assert mock_conn.commit.called


def _paquete_con_analisis(estado="pendiente"):
    from src.ingestion.models import (
        ActivosDistribucion, AnalisisInteraccion, HumanReviewControl, PaqueteDistribucion,
        PuntuacionRelevancia, ResumenComunidad,
    )

    analisis = [
        AnalisisInteraccion(
            id=f"i{n}", autor="Ana", canal="linkedin", tipo="feedback", texto="Excelente charla",
            sentimiento="Positivo", temas=["azure"],
            puntuacion_relevancia=PuntuacionRelevancia(
                evidencia_explicita=2, utilidad_comunitaria=1, claridad_contexto=1),
            motivo_seleccion="Comentario util para la comunidad", categoria_accion="faq_tip",
        )
        for n in (1, 2)
    ]
    return PaqueteDistribucion(
        status="exito",
        resumen_comunidad=ResumenComunidad(
            total_interacciones_procesadas=2, registros_validos=2,
            sentimiento_predominante="Positivo", temas_principales=["azure"],
        ),
        analisis_por_interaccion=analisis,
        activos_distribucion_generados=ActivosDistribucion(),
        control_revision_humana=HumanReviewControl(estado_decision=estado),
    )


def test_persistir_en_db_guarda_filas_y_la_decision_actualiza_la_misma_fila(tmp_path, monkeypatch):
    monkeypatch.setattr(azure_db, "DB_PATH", tmp_path / "prueba.db")
    monkeypatch.delenv("DB_CONNECTION_STRING", raising=False)

    paquete = _paquete_con_analisis()
    res = azure_db.persistir_en_db(paquete, "2026-10-25", origen_comunidad="linkedin")
    assert res["status"] == "guardado_en_db"
    assert res["interacciones_guardadas"] == 2

    stats = azure_db.consultar_estadisticas_db()
    assert stats["total_interacciones_guardadas"] == 2
    assert stats["total_paquetes_guardados"] == 1
    assert stats["ultimos_paquetes"][0]["estado"] == "pendiente"

    # Misma entrega con decision humana: actualiza la fila del borrador, no crea otra.
    paquete.control_revision_humana.estado_decision = "aprobado"
    paquete.control_revision_humana.revisor = "fabian"
    azure_db.persistir_en_db(paquete, "2026-10-25", con_interacciones=False)
    stats = azure_db.consultar_estadisticas_db()
    assert stats["total_paquetes_guardados"] == 1
    assert stats["ultimos_paquetes"][0]["estado"] == "aprobado"

    # Otro lote del mismo periodo (otra fecha de generacion) no pisa al anterior.
    otro = _paquete_con_analisis()
    otro.fecha_generacion = paquete.fecha_generacion.replace(year=2027)
    azure_db.persistir_en_db(otro, "2026-10-25")
    assert azure_db.consultar_estadisticas_db()["total_paquetes_guardados"] == 2


def test_persistir_en_db_no_lanza_si_la_base_falla(monkeypatch):
    def romper():
        raise RuntimeError("base caida")

    monkeypatch.setattr(azure_db, "obtener_conexion_db", romper)
    res = azure_db.persistir_en_db(_paquete_con_analisis(), "2026-10-25")
    assert res["status"] == "error_db"
    assert "base caida" in res["detalle_error"]


def test_persistir_en_db_es_atomico_si_falla_el_paquete(tmp_path, monkeypatch):
    monkeypatch.setattr(azure_db, "DB_PATH", tmp_path / "atomico.db")
    monkeypatch.delenv("DB_CONNECTION_STRING", raising=False)

    def romper(*args, **kwargs):
        raise RuntimeError("fallo al guardar el paquete")

    monkeypatch.setattr(azure_db, "_upsert_paquete", romper)
    res = azure_db.persistir_en_db(_paquete_con_analisis(), "2026-10-25")
    assert res["status"] == "error_db"
    # Las interacciones no quedan a medias: la transaccion se revirtio entera.
    stats = azure_db.consultar_estadisticas_db()
    assert stats["total_interacciones_guardadas"] == 0
    assert stats["total_paquetes_guardados"] == 0


def test_consultar_estadisticas_db_mock():
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value = mock_cursor
    mock_cursor.fetchone.side_effect = [(5,), (2,)]
    mock_cursor.fetchall.return_value = [("pkg-1", "2026-10-12", "aprobado", "nelson", "2026-10-12 10:00:00")]

    with patch.object(azure_db, "obtener_conexion_db", return_value=mock_conn):
        stats = azure_db.consultar_estadisticas_db()
        assert stats["total_interacciones_guardadas"] == 5
        assert stats["total_paquetes_guardados"] == 2
        assert len(stats["ultimos_paquetes"]) == 1
