"""Regresiones del corte con una base SQLite temporal."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bayosys"))

import guardian
import main
import pos
import pos_db
import pos_tui


class TestCorteBatch(unittest.TestCase):
    def setUp(self):
        temporal = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.multiple(
            pos_db, BASE_DIR=temporal, POS_DB=str(Path(temporal) / "pos.db"),
        ))
        pos_db.init_db()
        self.batch_id = date.today().strftime("%Y%m%d") + "-1"
        self.sesion = pos.iniciar_pos(self.batch_id, "prueba")
        pos_db.actualizar_stock("CHI", 10, "ajuste")

    def vender(self):
        self.sesion.nuevo_ticket()
        pos.agregar_chicharron(self.sesion, kg=2)
        return pos.cobrar(self.sesion, {"efectivo": 490})

    def confirmar(self):
        return pos.confirmar_corte(self.sesion, pos.preparar_corte(self.sesion))

    def test_efectivo_neto_y_captura_de_inventario(self):
        venta = self.vender()
        corte = self.confirmar()
        self.assertEqual(venta["cambio"], 30)
        self.assertEqual(corte["ventas_efectivo"], 460)
        self.assertEqual(corte["total_ventas"], 460)
        self.assertEqual(corte["a_entregar"], 210)

        pos_db.actualizar_stock("CHI", 1, "ajuste")
        guardado, = pos_db.get_cortes(batch_id=self.batch_id)
        self.assertEqual(guardado["chi_vendido_kg"], 2)
        self.assertEqual(guardado["stock_chi_kg"], 8)
        self.assertFalse(pos_db.corte_pendiente(self.batch_id))

    def test_venta_adicional_e_impresion(self):
        venta = self.vender()
        self.confirmar()
        pos_db.marcar_impreso(venta["ticket_id"])
        self.assertFalse(pos_db.corte_pendiente(self.batch_id))
        self.vender()
        self.assertTrue(main.hay_corte_pendiente(self.batch_id))

    def test_anular_ultimo_ticket_y_reemplazar_por_mismo_importe(self):
        venta = self.vender()
        corte_original = self.confirmar()
        pos_db.anular_ticket(venta["ticket_id"])
        self.assertTrue(pos_db.corte_pendiente(self.batch_id))
        self.assertEqual(pos.preparar_corte(self.sesion)["n_tickets"], 0)

        self.vender()
        self.assertEqual(pos.preparar_corte(self.sesion)["total_ventas"],
                         corte_original["total_ventas"])
        self.assertTrue(pos_db.corte_pendiente(self.batch_id))

    def test_gasto_sin_ventas_y_confirmacion_desactualizada(self):
        self.assertFalse(pos_db.corte_pendiente(self.batch_id))
        previa = pos.preparar_corte(self.sesion)
        pos_db.registrar_gasto(self.batch_id, "gas", 60)
        self.assertTrue(pos_db.corte_pendiente(self.batch_id))
        with self.assertRaises(pos_db.CorteDesactualizado):
            pos.confirmar_corte(self.sesion, previa)
        self.assertEqual(pos_db.get_cortes(batch_id=self.batch_id), [])
        self.assertEqual(self.confirmar()["total_gastos"], 60)
        self.assertFalse(pos_db.corte_pendiente(self.batch_id))

    def test_doble_confirmacion_concurrente_devuelve_el_mismo_corte(self):
        self.vender()
        previa = pos.preparar_corte(self.sesion)
        with ThreadPoolExecutor(max_workers=2) as pool:
            primera = pool.submit(pos_db.guardar_corte, self.batch_id, previa)
            segunda = pool.submit(pos_db.guardar_corte, self.batch_id, previa)
            self.assertEqual(primera.result(), segunda.result())
        self.assertEqual(len(pos_db.get_cortes(batch_id=self.batch_id)), 1)

    def test_migracion_preserva_corte_sin_revision(self):
        self.vender()
        with pos_db.conectar() as conn:
            conn.execute("DROP TABLE cortes")
            conn.execute(pos_db.SCHEMA.split("-- Cortes de caja\n")[1].split(";")[0])
            conn.execute(
                "INSERT INTO cortes (fecha, hora, batch_id, total_ventas) VALUES (?, ?, ?, ?)",
                (date.today().isoformat(), "12:30", self.batch_id, 490),
            )
        pos_db.init_db()
        pos_db.init_db()
        historico, = pos_db.get_cortes(batch_id=self.batch_id)
        self.assertEqual(historico["total_ventas"], 490)
        self.assertIsNone(historico["revision_caja"])
        self.assertIsNone(historico["stock_chi_kg"])
        self.assertTrue(pos_db.corte_pendiente(self.batch_id))

    def test_cancelar_cambio_de_batch_conserva_el_activo(self):
        self.vender()
        with (
            patch.object(main, "get_batch_activo", return_value=self.batch_id),
            patch.object(main, "_confirmar", return_value=False),
            patch.object(main, "imprimir"),
            patch.object(main, "set_batch_activo") as cambiar_activo,
            patch.object(main, "registrar_batch") as registrar_batch,
        ):
            main.flujo_registrar_batch()
        cambiar_activo.assert_not_called()
        registrar_batch.assert_not_called()
        self.assertEqual(pos_db.get_cortes(batch_id=self.batch_id), [])

    def test_pos_pide_confirmacion_nueva_y_esc_no_guarda(self):
        self.vender()
        pantalla = Mock()

        def teclas():
            # Enter sobre la vista vieja y Esc sobre la vista actualizada.
            pos_db.registrar_gasto(self.batch_id, "gas", 40)
            yield 10
            yield 27

        pantalla.getch.side_effect = teclas()
        with (
            patch.multiple(pos_tui, encabezado=Mock(), sadd=Mock(), hline=Mock(), pie=Mock()),
            patch("curses.color_pair", return_value=0),
        ):
            self.assertEqual(pos_tui.pantalla_corte(pantalla, self.sesion), "")
        self.assertEqual(pantalla.getch.call_count, 2)
        self.assertEqual(pos_db.get_cortes(batch_id=self.batch_id), [])

    def test_guardian_revisa_gasto_posterior_y_guarda_sin_stock_actual(self):
        self.vender()
        with (
            patch.object(guardian, "cargar_batches", return_value=[SimpleNamespace(id=self.batch_id)]),
            patch.object(guardian, "pedir", return_value=""),
            patch.object(guardian, "imprimir"),
        ):
            self.assertFalse(guardian.dia_tiene_corte_caja("2026-01-01"))
            guardian._resolver_corte_caja("2026-01-01", [self.batch_id])
            corte, = pos_db.get_cortes(batch_id=self.batch_id)
            self.assertIsNone(corte["stock_chi_kg"])
            self.assertEqual(corte["chi_vendido_kg"], 2)
            self.assertTrue(guardian.dia_tiene_corte_caja("2026-01-01"))
            pos_db.registrar_gasto(self.batch_id, "gas", 40)
            self.assertFalse(guardian.dia_tiene_corte_caja("2026-01-01"))
