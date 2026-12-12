"""Lectura y escritura rápidas del libro: mismos valores que antes, y el texto que empieza por «=» ya no se pierde."""
import unittest
from datetime import datetime
from io import BytesIO

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from sava_app import schema
from sava_app.demo import build_demo_workbook
from sava_app.schema import SHEET_SCHEMAS, frames_equal, load_workbook_bytes, serialize_workbook


def _with_odd_values():
    wb = build_demo_workbook()
    log = wb["7_Log_Trazabilidad"].astype(object)
    column = "detalle_cambio"
    extra = []
    for value in (datetime(2026, 12, 10, 9, 30), pd.Timestamp("2026-12-01"), True, np.int64(7), np.float64(2.5),
                  float("nan"), None, pd.NaT, "001", "=1+1", "texto"):
        row = log.iloc[:1].copy()
        row.iloc[0, list(log.columns).index(column)] = value
        extra.append(row)
    wb["7_Log_Trazabilidad"] = pd.concat([log, *extra], ignore_index=True).astype(object)
    return wb, column


def _pandas_serialize(workbook):
    """La serialización anterior (DataFrame.to_excel), para comparar."""
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for name in SHEET_SCHEMAS:
            workbook[name].to_excel(writer, sheet_name=name, index=False)
    return output.getvalue()


class FastIoTests(unittest.TestCase):
    def test_formula_like_text_survives_a_round_trip(self):
        wb, column = _with_odd_values()
        loaded = load_workbook_bytes(serialize_workbook(wb))
        self.assertIn("=1+1", loaded["7_Log_Trazabilidad"][column].tolist())
        before = load_workbook_bytes(_pandas_serialize(wb), ("openpyxl",))
        self.assertNotIn("=1+1", before["7_Log_Trazabilidad"][column].tolist())  # el fallo que se corrige

    def test_new_writer_keeps_every_other_value_and_type(self):
        wb, column = _with_odd_values()
        old = load_workbook_bytes(_pandas_serialize(wb), ("openpyxl",))
        new = load_workbook_bytes(serialize_workbook(wb), ("openpyxl",))
        for name in SHEET_SCHEMAS:
            for col in SHEET_SCHEMAS[name]:
                for a, b in zip(old[name][col], new[name][col]):
                    if b == "=1+1":
                        continue
                    if pd.api.types.is_scalar(a) and pd.isna(a):
                        self.assertTrue(pd.isna(b), (name, col))
                    else:
                        self.assertEqual((a, type(a)), (b, type(b)), (name, col))

    def test_header_is_bold_and_formula_cell_is_text(self):
        wb, _ = _with_odd_values()
        book = load_workbook(BytesIO(serialize_workbook(wb)))
        sheet = book["7_Log_Trazabilidad"]
        self.assertTrue(sheet.cell(1, 1).font.bold)
        self.assertFalse(any(cell.data_type == "f" for row in sheet.iter_rows() for cell in row))

    def test_both_readers_agree(self):
        if "calamine" not in schema.READ_ENGINES:
            self.skipTest("python-calamine no está instalado")
        wb, _ = _with_odd_values()
        content = serialize_workbook(wb)
        fast, slow = load_workbook_bytes(content, ("calamine",)), load_workbook_bytes(content, ("openpyxl",))
        self.assertTrue(frames_equal(fast, slow))
        for name in fast:
            for col in fast[name].columns:
                self.assertEqual([type(v) for v in fast[name][col]], [type(v) for v in slow[name][col]], (name, col))

    def test_falls_back_when_the_first_reader_fails(self):
        content = serialize_workbook(build_demo_workbook())
        loaded = load_workbook_bytes(content, ("motor-inexistente", "openpyxl"))
        self.assertEqual(list(loaded), list(SHEET_SCHEMAS))
        with self.assertRaises(ValueError):
            load_workbook_bytes(b"no es un excel")


if __name__ == "__main__":
    unittest.main()
