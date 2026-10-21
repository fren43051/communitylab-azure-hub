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
