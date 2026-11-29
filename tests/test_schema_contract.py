import json
import unittest
from pathlib import Path

import pandas as pd

from sava_app.schema import (
    SHEET_SCHEMAS, compare_headers, create_empty_workbook, is_safe_repo_path, load_workbook_bytes,
    serialize_workbook, validate_workbook, workbook_warnings,
)
from support import sample_workbook

# Copia LITERAL del contrato maestro (independiente de schema.py): si alguien lo altera, falla.
MASTER_CONTRACT = {
    "0_Parametros": ["clave", "valor", "descripcion"],
    "1_Usuarios": ["user_id", "nombre_completo", "contrato_cps", "rol", "area", "correo", "password_hash",
                   "horas_mes_base", "activo"],
    "2_Clientes_Ventas": ["venta_id", "empresa_nombre", "contacto_nombre", "telefono", "correo_cliente", "ciudad",
                          "segmento", "cumple_filtro_3de4", "etapa_embudo", "producto", "incluye_setup",
                          "incluye_care", "valor_unico_cop", "valor_mensual_cop", "forma_pago",
                          "monto_recaudado_cop", "orden_cierre_mes", "autorizacion_datos_1581", "fecha_creacion",
                          "fecha_cierre"],
    "3_Tareas": ["tarea_id", "titulo", "descripcion", "estado", "prioridad", "asignado_a_id", "creado_por_id",
                 "venta_id", "fecha_asignacion", "fecha_limite", "fecha_completada", "horas_estimadas",
                 "horas_reales", "es_hora_extra", "comentarios"],
    "4_Documentos_Venta": ["doc_id", "venta_id", "tipo_documento", "nombre_archivo", "ruta_repo_privado",
                           "tamano_kb", "subido_por_id", "fecha_subida", "notas"],
    "5_Workspace_Google": ["ws_doc_id", "tipo", "titulo", "google_file_id", "url_edicion", "venta_id", "tarea_id",
                           "creado_por_id", "fecha_creacion", "ultima_actualizacion"],
    "6_Calendario_Eventos": ["evento_id", "tipo_evento", "titulo", "venta_id", "responsable_id",
                             "fecha_inicio_iso", "fecha_fin_iso", "modalidad", "ubicacion_o_link",
                             "google_event_id", "estado", "notas_resultado"],
    "7_Log_Trazabilidad": ["log_id", "timestamp_cot", "usuario_id", "modulo", "entidad_id", "accion",
                           "detalle_cambio", "correo_enviado", "destinatarios"],
}


class ContractTests(unittest.TestCase):
    def test_schema_is_exactly_the_master_contract_in_order(self):
        self.assertEqual(list(SHEET_SCHEMAS), list(MASTER_CONTRACT))
        for sheet, columns in MASTER_CONTRACT.items():
            self.assertEqual(SHEET_SCHEMAS[sheet], columns, sheet)

    def test_vendedor_id_is_not_silently_added(self):
        self.assertNotIn("vendedor_id", SHEET_SCHEMAS["2_Clientes_Ventas"])

    def test_schema_matches_real_private_workbook_headers(self):
        fixture = Path(__file__).parent / "fixtures" / "contrato_headers_workbook_real.json"
        real = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(real, MASTER_CONTRACT)
        self.assertEqual(real, SHEET_SCHEMAS)

    def test_empty_workbook_round_trips_with_exact_headers(self):
        loaded = load_workbook_bytes(create_empty_workbook())
        self.assertEqual(compare_headers(loaded), [])
        validate_workbook(loaded)

    def test_sample_workbook_is_valid_and_round_trips(self):
        workbook = sample_workbook()
        validate_workbook(workbook)
        restored = load_workbook_bytes(serialize_workbook(workbook))
        validate_workbook(restored)
        self.assertEqual(list(restored), list(MASTER_CONTRACT))

    def test_extra_missing_or_reordered_columns_are_rejected(self):
        workbook = sample_workbook()
        workbook["3_Tareas"]["extra"] = ""
        with self.assertRaisesRegex(ValueError, "encabezados esperados"):
            validate_workbook(workbook)
        workbook = sample_workbook()
        workbook["1_Usuarios"] = workbook["1_Usuarios"][list(reversed(SHEET_SCHEMAS["1_Usuarios"]))]
        with self.assertRaisesRegex(ValueError, "encabezados esperados"):
            validate_workbook(workbook)
        workbook = sample_workbook()
        del workbook["7_Log_Trazabilidad"]
        with self.assertRaisesRegex(ValueError, "Hojas faltantes"):
            validate_workbook(workbook)
        workbook = sample_workbook()
        workbook["9_Extra"] = pd.DataFrame()
        with self.assertRaisesRegex(ValueError, "no reconocidas"):
            validate_workbook(workbook)

    def test_old_reduced_schema_is_rejected(self):
        legacy = {"0_Parametros": pd.DataFrame(columns=["clave", "valor"])}
        self.assertTrue(compare_headers(legacy))

    def test_duplicates_orphans_and_vocabularies_are_rejected(self):
        workbook = sample_workbook()
        workbook["1_Usuarios"] = pd.concat([workbook["1_Usuarios"], workbook["1_Usuarios"]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "duplicados"):
            validate_workbook(workbook)
        cases = [
            ("3_Tareas", "asignado_a_id", "USR-404", "referencias no válidas"),
            ("3_Tareas", "venta_id", "VTA-404", "referencias no válidas"),
            ("6_Calendario_Eventos", "responsable_id", "USR-404", "referencias no válidas"),
            ("3_Tareas", "estado", "Inventado", "etapa no reconocida"),
            ("3_Tareas", "prioridad", "Crítica", "prioridad no reconocida"),
            ("1_Usuarios", "rol", "Superadmin", "rol no reconocido"),
            ("1_Usuarios", "correo", "no-es-correo", "correo no válido"),
            ("6_Calendario_Eventos", "estado", "Rara", "estado no reconocido"),
            ("2_Clientes_Ventas", "valor_unico_cop", -5, "número finito"),
            ("2_Clientes_Ventas", "valor_unico_cop", float("inf"), "número finito"),
            ("3_Tareas", "fecha_limite", "mañana", "fecha ISO"),
            ("3_Tareas", "es_hora_extra", "tal vez", "verdadero/falso"),
            ("3_Tareas", "tarea_id", "TSK 1", "ID no válido"),
        ]
        for sheet, column, value, message in cases:
            with self.subTest(sheet=sheet, column=column, value=value):
                workbook = sample_workbook()
                workbook[sheet][column] = workbook[sheet][column].astype(object)
                workbook[sheet].loc[0, column] = value
                with self.assertRaisesRegex(ValueError, message):
                    validate_workbook(workbook)

    def test_event_end_must_follow_start(self):
        workbook = sample_workbook()
        workbook["6_Calendario_Eventos"].loc[0, "fecha_fin_iso"] = "2026-12-03T08:00"
        with self.assertRaisesRegex(ValueError, "posterior al inicio"):
            validate_workbook(workbook)

    def test_required_fields_are_enforced(self):
        workbook = sample_workbook()
        workbook["3_Tareas"].loc[0, "titulo"] = ""
        with self.assertRaisesRegex(ValueError, "titulo es obligatorio"):
            validate_workbook(workbook)

    def test_repo_paths_block_traversal_and_foreign_prefixes(self):
        for bad in ("../secreto.txt", "documentos/../x", "/documentos/a", "documentos\\a", "data/sava.xlsx",
                    "documentos//a", "documentos/.oculto", "documentos/a\x00b", ""):
            self.assertFalse(is_safe_repo_path(bad, prefix="documentos/"), bad)
        self.assertTrue(is_safe_repo_path("documentos/VTA-1/DOC-1__plan.txt", prefix="documentos/"))
        workbook = sample_workbook()
        workbook["4_Documentos_Venta"].loc[0, "ruta_repo_privado"] = "documentos/../data/sava_company.xlsx"
        with self.assertRaisesRegex(ValueError, "ruta_repo_privado no válida"):
            validate_workbook(workbook)

    def test_google_ids_and_urls_are_validated(self):
        workbook = sample_workbook()
        workbook["5_Workspace_Google"].loc[0, "url_edicion"] = "https://evil.test/x"
        with self.assertRaisesRegex(ValueError, "docs.google.com"):
            validate_workbook(workbook)

    def test_password_hash_is_never_blocking_but_is_flagged(self):
        workbook = sample_workbook()
        validate_workbook(workbook)
        self.assertTrue(workbook_warnings(workbook))
        workbook["1_Usuarios"]["password_hash"] = ""
        self.assertEqual(workbook_warnings(workbook), [])


if __name__ == "__main__":
    unittest.main()
