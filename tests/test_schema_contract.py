import json
import unittest
from pathlib import Path

import pandas as pd

from sava_app.schema import (
    CONTRACT_V1, CONTRACT_V2, OUTREACH_SHEET, SHEET_SCHEMAS, V2_ADDED_COLUMNS, V2_NEW_SHEETS, V3_NEW_SHEETS, compare_headers, create_empty_workbook,
    detect_version, is_safe_repo_path, load_workbook_bytes, serialize_workbook, upgrade_to_current,
    validate_workbook, workbook_warnings,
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
    def test_v1_is_the_literal_master_contract(self):
        self.assertEqual(CONTRACT_V1, MASTER_CONTRACT)

    def test_v2_only_appends_columns_and_sheets_never_reorders_v1(self):
        self.assertEqual(list(SHEET_SCHEMAS)[:8], list(MASTER_CONTRACT))
        for sheet, columns in MASTER_CONTRACT.items():
            self.assertEqual(SHEET_SCHEMAS[sheet][:len(columns)], columns, sheet)
            self.assertEqual(SHEET_SCHEMAS[sheet][len(columns):], V2_ADDED_COLUMNS.get(sheet, []), sheet)
        self.assertEqual(list(SHEET_SCHEMAS)[8:], list(V2_NEW_SHEETS) + list(V3_NEW_SHEETS))

    def test_vendedor_id_exists_only_from_v2_at_the_end(self):
        self.assertNotIn("vendedor_id", CONTRACT_V1["2_Clientes_Ventas"])
        self.assertEqual(SHEET_SCHEMAS["2_Clientes_Ventas"][-2:], ["vendedor_id", "covendedor_id"])

    def test_v1_workbook_upgrades_to_current_without_losing_data_and_is_idempotent(self):
        v1 = {n: pd.DataFrame(columns=c) for n, c in CONTRACT_V1.items()}
        v1["0_Parametros"] = pd.DataFrame([{"clave": "k", "valor": "v", "descripcion": "d"}])
        self.assertEqual(detect_version(v1), "v1")
        upgraded, changed = upgrade_to_current(v1)
        self.assertTrue(changed)
        self.assertEqual(detect_version(upgraded), "v3")
        validate_workbook(upgraded)
        self.assertEqual(upgraded["0_Parametros"].loc[0, "valor"], "v")
        again, changed_again = upgrade_to_current(upgraded)
        self.assertFalse(changed_again)
        self.assertEqual(list(again), list(SHEET_SCHEMAS))

    def test_v2_workbook_gains_only_the_outreach_sheet_and_keeps_every_row(self):
        v2 = {n: f for n, f in sample_workbook().items() if n in CONTRACT_V2}
        self.assertEqual(detect_version(v2), "v2")
        upgraded, changed = upgrade_to_current(v2)
        self.assertTrue(changed)
        validate_workbook(upgraded)
        self.assertEqual(set(upgraded) - set(v2), {OUTREACH_SHEET})
        self.assertEqual(len(upgraded[OUTREACH_SHEET]), 0)
        for name, frame in v2.items():
            self.assertEqual(len(upgraded[name]), len(frame), name)

    def test_unknown_layouts_are_not_upgraded(self):
        with self.assertRaises(ValueError):
            upgrade_to_current({"0_Parametros": pd.DataFrame(columns=["clave", "valor"])})

    def test_system_actor_id_is_reserved(self):
        workbook = sample_workbook()
        workbook["1_Usuarios"].loc[1, "user_id"] = "SISTEMA"
        workbook["3_Tareas"] = workbook["3_Tareas"].iloc[0:0]
        workbook["2_Clientes_Ventas"] = workbook["2_Clientes_Ventas"].iloc[0:0]
        workbook["4_Documentos_Venta"] = workbook["4_Documentos_Venta"].iloc[0:0]
        workbook["5_Workspace_Google"] = workbook["5_Workspace_Google"].iloc[0:0]
        workbook["6_Calendario_Eventos"] = workbook["6_Calendario_Eventos"].iloc[0:0]
        with self.assertRaisesRegex(ValueError, "reservado"):
            validate_workbook(workbook)

    def test_schema_matches_real_private_workbook_headers(self):
        fixture = Path(__file__).parent / "fixtures" / "contrato_headers_workbook_real.json"
        real = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(real, MASTER_CONTRACT)
        # El workbook real (v1) se reconoce y se actualiza a la versión vigente sin pérdida.
        frames = {name: pd.DataFrame(columns=columns) for name, columns in real.items()}
        self.assertEqual(detect_version(frames), "v1")
        upgraded, changed = upgrade_to_current(frames)
        self.assertTrue(changed)
        validate_workbook(upgraded)

    def test_empty_workbook_round_trips_with_exact_headers(self):
        loaded = load_workbook_bytes(create_empty_workbook())
        self.assertEqual(compare_headers(loaded), [])
        validate_workbook(loaded)

    def test_sample_workbook_is_valid_and_round_trips(self):
        workbook = sample_workbook()
        validate_workbook(workbook)
        restored = load_workbook_bytes(serialize_workbook(workbook))
        validate_workbook(restored)
        self.assertEqual(list(restored), list(SHEET_SCHEMAS))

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
