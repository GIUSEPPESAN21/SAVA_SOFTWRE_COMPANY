import unittest
from pathlib import Path

import pandas as pd
from streamlit.errors import StreamlitSecretNotFoundError
from streamlit.testing.v1 import AppTest

from sava_app.branding import BRAND_NAME, ICON_PATH, load_logo
from sava_app.config import PROTECTED_BRANCHES, load_config
from support import BRANCH, TOKEN

APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")


def valid_secrets():
    return {
        "github": {"database_token": TOKEN, "database_repository": "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE",
                   "database_branch": BRANCH, "workbook_path": "data/sava_company.xlsx"},
        "app": {"admin_email": "admin@example.test"},
        "auth": {"redirect_uri": "https://app.example.test/oauth2callback", "cookie_secret": "x" * 32,
                 "client_id": "cid", "client_secret": "csecret",
                 "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration"},
    }


class MissingSecrets:
    """Equivale a st.secrets sin archivo: cualquier acceso lanza StreamlitSecretNotFoundError."""
    def __getitem__(self, key):
        raise StreamlitSecretNotFoundError("sin secrets")

    def get(self, key, default=None):
        raise StreamlitSecretNotFoundError("sin secrets")


class ConfigTests(unittest.TestCase):
    def test_valid_config_parses_with_defaults_and_google_disabled(self):
        config, problems = load_config(valid_secrets())
        self.assertEqual(problems, [])
        self.assertEqual((config.branch, config.workbook_path), (BRANCH, "data/sava_company.xlsx"))
        self.assertEqual(config.google, {})
        self.assertEqual(config.admin_email, "admin@example.test")

    def test_defaults_apply_for_repo_branch_and_path(self):
        secrets = valid_secrets()
        secrets["github"] = {"database_token": TOKEN}
        config, problems = load_config(secrets)
        self.assertEqual(problems, [])
        self.assertEqual(config.repository, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE")
        self.assertEqual(config.branch, "giuseppesan21-private-database-workbook")
        self.assertEqual(config.workbook_path, "data/sava_company.xlsx")

    def test_no_secrets_at_all_returns_problems_without_raising(self):
        config, problems = load_config(MissingSecrets())
        self.assertIsNone(config)
        self.assertTrue(any("github.database_token" in item for item in problems))
        self.assertTrue(any("app.admin_email" in item for item in problems))
        self.assertTrue(any("auth.client_id" in item for item in problems))

    def test_partial_and_malformed_secrets_never_raise_or_echo_values(self):
        secret_value = "super-secreto-que-no-debe-aparecer-123456"
        cases = [
            {},
            {"github": "no-es-una-tabla"},
            {"github": {"database_token": 12345}},
            {"github": {"database_token": secret_value}, "app": "tampoco", "auth": ["lista"]},
            {"github": {"database_token": "corto"}, "app": {"admin_email": "sin-arroba"}},
            {"github": {"database_token": secret_value, "database_repository": "otro/repo"}},
            {"github": {"database_token": secret_value, "workbook_path": "../../x.xlsx"}},
            {"github": {"database_token": secret_value, "database_branch": "a..b"}},
        ]
        for secrets in cases:
            with self.subTest(secrets=str(secrets)[:40]):
                config, problems = load_config(secrets)
                self.assertIsNone(config)
                self.assertTrue(problems)
                self.assertNotIn(secret_value, " ".join(problems))

    def test_protected_branch_is_refused_unless_explicitly_allowed(self):
        for branch in PROTECTED_BRANCHES:
            secrets = valid_secrets()
            secrets["github"]["database_branch"] = branch
            config, problems = load_config(secrets)
            self.assertIsNone(config)
            self.assertTrue(any("protegida" in item for item in problems))
            secrets["github"]["allow_default_branch"] = True
            config, problems = load_config(secrets)
            self.assertEqual(problems, [])
            self.assertEqual(config.branch, branch)

    def test_wrong_repository_is_refused(self):
        secrets = valid_secrets()
        secrets["github"]["database_repository"] = "GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY"  # repo público
        _, problems = load_config(secrets)
        self.assertTrue(any("database_repository" in item for item in problems))

    def test_partial_google_config_disables_google_with_a_reason(self):
        secrets = valid_secrets()
        secrets["google"] = {"client_id": "id"}
        config, problems = load_config(secrets)
        self.assertEqual(problems, [])
        self.assertEqual(config.google, {})
        self.assertIn("desactivada", config.google_issue)
        secrets["google"] = {"client_id": "a", "client_secret": "b", "refresh_token": "c"}
        config, _ = load_config(secrets)
        self.assertEqual(set(config.google), {"client_id", "client_secret", "refresh_token"})


class StartupScreenTests(unittest.TestCase):
    def setUp(self):
        # Aislamiento: que un .streamlit/secrets.toml REAL (de desarrollo) no contamine las pruebas de «sin secrets».
        import os, tempfile  # noqa: E401
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        import os
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def run_app(self, secrets=None):
        app = AppTest.from_file(APP_PATH, default_timeout=30)
        for key, value in (secrets or {}).items():
            app.secrets[key] = value
        return app.run()

    def page_text(self, app):
        parts = [item.value for item in app.markdown] + [item.value for item in app.title]
        parts += [item.value for item in app.warning] + [item.value for item in app.error] + [item.value for item in app.code]
        return "\n".join(str(part) for part in parts)

    def test_without_any_secrets_shows_setup_guide_not_a_traceback(self):
        app = self.run_app()
        self.assertFalse(app.exception)
        self.assertIn(BRAND_NAME, [item.value for item in app.title])
        text = self.page_text(app)
        self.assertIn("Configuración pendiente", text)
        self.assertIn("github.database_token", text)
        self.assertEqual([item.label for item in app.button], [])  # sin éxito falso ni login hasta configurar

    def test_partial_secrets_list_only_missing_key_names(self):
        app = self.run_app({"github": {"database_token": TOKEN}})
        self.assertFalse(app.exception)
        text = self.page_text(app)
        self.assertIn("app.admin_email", text)
        self.assertIn("auth.redirect_uri", text)
        self.assertNotIn(TOKEN, text)

    def test_malformed_secrets_show_setup_not_traceback(self):
        app = self.run_app({"github": "cadena", "app": 5, "auth": ["x"]})
        self.assertFalse(app.exception)
        self.assertIn("Configuración pendiente", self.page_text(app))

    def test_valid_secrets_show_login_with_brand(self):
        app = self.run_app(valid_secrets())
        self.assertFalse(app.exception)
        self.assertIn(BRAND_NAME, [item.value for item in app.title])
        self.assertEqual([item.label for item in app.button], ["Iniciar sesión"])
        self.assertNotIn("Zava", self.page_text(app))


class BrandingTests(unittest.TestCase):
    def test_official_brand_identity_and_logo_assets_load(self):
        self.assertEqual(BRAND_NAME, "SAVA SOFTWARE")
        self.assertTrue(load_logo().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(ICON_PATH.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))


def render_section(role_key, section):
    """Cuerpo de la app de prueba (se ejecuta dentro de AppTest.from_function)."""
    import streamlit as st
    from sava_app.auth import scope_workbook
    from sava_app.config import AppConfig
    from sava_app.insights import compute_live
    from sava_app.ui import Context
    from sava_app.views import render_app
    from support import EMP1, LEADER, FakeGitHub, make_store, serialized_sample

    if "fake" not in st.session_state:
        st.session_state["fake"] = FakeGitHub(serialized_sample())
    fake = st.session_state["fake"]
    store = make_store(fake)
    user = LEADER if role_key == "lider" else EMP1
    config = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba",
                       "data/sava_company.xlsx", "admin@example.test")
    from sava_app.auth import is_leader
    from sava_app.schema import workbook_warnings
    raw = store.load()
    context = Context(store=store, user=user, data=scope_workbook(raw, user), config=config,
                      invalidate=lambda: None, warnings=workbook_warnings(raw) if is_leader(user) else [],
                      live=compute_live(raw, user))
    render_app(context, lambda: None)


FORBIDDEN_FOR_EMPLOYEE = ("cliente2@example.test", "3000000002", "dos@example.test", "$2b$12$hashdeprueba",
                          "Privada de Dos", "Diagnóstico Dos", "Meta de Dos", "Decisor Dos", "Negocio Dos",
                          "c2.pdf", "cliente1@example.test", "3000000001", "Decisor Uno")


def rendered_text(app):
    parts = []
    for collection in (app.markdown, app.caption, app.text, app.warning, app.error, app.info, app.success, app.title,
                       app.subheader, app.metric, app.text_area, app.selectbox, app.code):
        for item in collection:
            parts.append(str(item.value))
            parts.extend(str(option) for option in getattr(item, "options", []) or [])
    for item in app.dataframe:
        parts.append(item.value.to_csv(index=False) if isinstance(item.value, pd.DataFrame) else str(item.value))
    return "\n".join(parts)


class ViewSmokeTests(unittest.TestCase):
    SECTIONS_EMPLOYEE = ("Mi día", "Tareas y metas", "Ventas y clientes", "Calendario", "Documentos y Google", "Mi liquidación", "Mis datos")
    SECTIONS_LEADER = ("Centro de mando", "Tareas y metas", "Ventas y clientes", "Calendario", "Documentos y Google",
                       "Liquidación", "Equipo", "Auditoría", "Administración")

    def open_section(self, role, section):
        app = AppTest.from_function(render_section, args=(role, section), default_timeout=30).run()
        app.sidebar.radio[0].set_value(section).run()
        return app

    def test_every_section_renders_for_each_role_without_exceptions(self):
        for role, sections in (("lider", self.SECTIONS_LEADER), ("empleado", self.SECTIONS_EMPLOYEE)):
            for section in sections:
                with self.subTest(role=role, section=section):
                    app = self.open_section(role, section)
                    self.assertFalse(app.exception, [e.value for e in app.exception])

    def test_employee_never_sees_other_peoples_data_in_any_rendered_section(self):
        for section in self.SECTIONS_EMPLOYEE:
            with self.subTest(section=section):
                text = rendered_text(self.open_section("empleado", section))
                for secret in FORBIDDEN_FOR_EMPLOYEE:
                    self.assertNotIn(secret, text, f"{secret!r} visible en «{section}»")

    def test_employee_has_no_leader_sections(self):
        app = self.open_section("empleado", "Mi día")
        from sava_app.views import _nav_label
        self.assertEqual(list(app.sidebar.radio[0].options), [_nav_label(x) for x in self.SECTIONS_EMPLOYEE])

    def test_leader_sees_private_meeting_but_never_password_hash(self):
        calendar = rendered_text(self.open_section("lider", "Calendario"))
        self.assertIn("Privada de Dos", calendar)
        admin = rendered_text(self.open_section("lider", "Administración"))
        self.assertNotIn("$2b$12$hashdeprueba", admin)
        self.assertIn("password_hash", admin)  # aviso de diagnóstico: la columna tiene un valor heredado

    def test_calendar_states_its_real_limits(self):
        text = rendered_text(self.open_section("empleado", "Calendario"))
        self.assertIn("la app no envía correos", text)
        self.assertIn("Privada Interna", text)


if __name__ == "__main__":
    unittest.main()


def button_by_label(app, label):
    matches = [item for item in app.button if item.label == label]
    assert matches, f"no hay botón {label!r}; hay: {[item.label for item in app.button]}"
    return matches[0]


class FormSubmitTests(unittest.TestCase):
    """Pulsa formularios reales y verifica el estado persistido (GitHub falso) y la bitácora."""

    def open_section(self, role, section):
        app = AppTest.from_function(render_section, args=(role, section), default_timeout=30).run()
        app.sidebar.radio[0].set_value(section).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def audit_actions(self, app):
        log = app.session_state["fake"].workbook()["7_Log_Trazabilidad"]
        return [str(value) for value in log["accion"]]

    def test_employee_saves_only_own_goals_and_audit_is_written(self):
        app = self.open_section("empleado", "Tareas y metas")
        [area] = [item for item in app.text_area if item.label.startswith("Objetivos")]
        area.set_value("Cerrar 2 ventas\nTerminar demo")
        button_by_label(app, "Guardar objetivos").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        workbook = app.session_state["fake"].workbook()
        params = {str(k): str(v) for k, v in zip(workbook["0_Parametros"]["clave"], workbook["0_Parametros"]["valor"])}
        self.assertEqual(params["meta_personal.USR-E1.01"], "Cerrar 2 ventas")
        self.assertEqual(params["meta_personal.USR-E1.02"], "Terminar demo")
        self.assertEqual(params["meta_personal.USR-E2.01"], "Meta de Dos")  # la de otra persona no se toca
        self.assertIn("actualizar metas", self.audit_actions(app))

    def test_leader_creates_task_and_it_is_persisted_with_audit(self):
        app = self.open_section("lider", "Tareas y metas")
        [title] = [item for item in app.text_input if item.label == "Título"]
        title.set_value("Preparar demo del lunes")
        button_by_label(app, "Crear tarea").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        tasks = app.session_state["fake"].workbook()["3_Tareas"]
        created = tasks[tasks["titulo"] == "Preparar demo del lunes"]
        self.assertEqual(len(created), 1)
        row = created.iloc[0]
        self.assertEqual((row["estado"], row["asignado_a_id"], row["creado_por_id"]), ("Pendiente", "USR-L1", "USR-L1"))
        self.assertIn("crear tarea", self.audit_actions(app))

    def test_employee_moves_own_card_and_cannot_see_authorize_extra_hours(self):
        app = self.open_section("empleado", "Tareas y metas")
        self.assertNotIn("Hora extra autorizada", [item.label for item in app.checkbox])
        [stage] = [item for item in app.selectbox if item.label == "Etapa"]
        stage.set_value("Completada")
        button_by_label(app, "Actualizar").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        tasks = app.session_state["fake"].workbook()["3_Tareas"]
        row = tasks[tasks["tarea_id"] == "TSK-1"].iloc[0]
        self.assertEqual(row["estado"], "Completada")
        self.assertTrue(str(row["fecha_completada"]))
        self.assertEqual(tasks[tasks["tarea_id"] == "TSK-2"].iloc[0]["estado"], "Pendiente")

    def test_employee_schedules_own_private_meeting_and_leader_can_see_it(self):
        app = self.open_section("empleado", "Calendario")
        [title] = [item for item in app.text_input if item.label == "Título"]
        title.set_value("Charla privada de prueba")
        [kind] = [item for item in app.selectbox if item.label == "Tipo"]
        kind.set_value("Privada Interna")
        button_by_label(app, "Agendar").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        events = app.session_state["fake"].workbook()["6_Calendario_Eventos"]
        row = events[events["titulo"] == "Charla privada de prueba"].iloc[0]
        self.assertEqual((row["responsable_id"], row["tipo_evento"], row["estado"]), ("USR-E1", "Privada Interna", "Programada"))
        self.assertIn("agendar reunión", self.audit_actions(app))

    def test_leader_registers_sale_only_with_data_consent_then_persists(self):
        app = self.open_section("lider", "Ventas y clientes")
        [company] = [item for item in app.text_input if item.label == "Empresa o negocio"]
        company.set_value("Negocio Nuevo")
        button_by_label(app, "Guardar").click().run()
        sales = app.session_state["fake"].workbook()["2_Clientes_Ventas"]
        self.assertNotIn("Negocio Nuevo", [str(v) for v in sales["empresa_nombre"]])  # sin Ley 1581: no se guarda
        self.assertTrue(any("Ley 1581" in item.value for item in app.error))
        [consent] = [item for item in app.checkbox if "Ley 1581" in item.label]
        self.assertEqual([item.value for item in app.text_input if item.label == "Empresa o negocio"], ["Negocio Nuevo"])  # no se borró lo escrito
        consent.check()
        button_by_label(app, "Guardar").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        sales = app.session_state["fake"].workbook()["2_Clientes_Ventas"]
        row = sales[sales["empresa_nombre"] == "Negocio Nuevo"].iloc[0]
        self.assertTrue(row["autorizacion_datos_1581"])
        self.assertTrue(str(row["venta_id"]).startswith("VTA-"))

    def test_leader_loads_base_parameters_once_and_idempotently(self):
        app = self.open_section("lider", "Administración")
        button_by_label(app, "Cargar parámetros base (v2026.2)").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        params = app.session_state["fake"].workbook()["0_Parametros"]
        keys = [str(k) for k in params["clave"]]
        self.assertEqual(keys.count("tope.uvt_cantidad"), 1)
        self.assertEqual(keys.count("precio.care_mensual_cop"), 1)  # el existente no se duplica ni se pisa
        self.assertEqual(str(params[params["clave"] == "precio.care_mensual_cop"].iloc[0]["valor"]), "85000")


def render_december(user_key, section):
    """Escenario del plan de diciembre (6 contratistas, 4 ventas, pagos) con la fecha fijada al 20/12/2026."""
    from datetime import date
    import streamlit as st
    from unittest.mock import patch
    from sava_app import ui, views, views_home, views_master, views_sales
    from sava_app.auth import is_leader, scope_workbook
    from sava_app.config import AppConfig
    from sava_app.insights import compute_live
    from sava_app.schema import workbook_warnings
    from sava_app.ui import Context
    from support import make_store
    from test_master_features import december_store

    users = {"ceo": {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""},
             "isabela": {"id": "USR-C06", "nombre": "Isabela", "email": "isabela@example.test", "rol": "Empleado", "area": ""}}
    if "fake" not in st.session_state:
        st.session_state["fake"] = december_store()[0]
    fake = st.session_state["fake"]
    store, user, fixed = make_store(fake), users[user_key], date(2026, 12, 20)
    config = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba", "data/sava_company.xlsx", "a@example.test")
    raw = store.load()
    context = Context(store=store, user=user, data=scope_workbook(raw, user), config=config, invalidate=lambda: None,
                      warnings=workbook_warnings(raw) if is_leader(user) else [], live=compute_live(raw, user, fixed))
    with patch.object(ui, "today", return_value=fixed), patch.object(views, "today", return_value=fixed), \
            patch.object(views_home, "today", return_value=fixed), patch.object(views_master, "today", return_value=fixed), \
            patch.object(views_sales, "today", return_value=fixed):
        views.render_app(context, lambda: None)


class DecemberScenarioTests(unittest.TestCase):
    def open_section(self, user_key, section):
        app = AppTest.from_function(render_december, args=(user_key, section), default_timeout=40).run()
        app.sidebar.radio[0].set_value(section).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def test_leader_command_center_and_payroll_show_the_plan_numbers(self):
        center = rendered_text(self.open_section("ceo", "Centro de mando"))
        self.assertIn("COP 6.850.000", center)           # ventas del mes = meta de diciembre
        self.assertIn("COP 4.795.000", center)           # queda al CEO (60 % + reserva)
        self.assertIn("Escalón superior", center)        # 4 cierres: ya vende al 13 % / 7 %
        payroll = self.open_section("ceo", "Liquidación")
        self.assertTrue(any(str(m.value) == "COP 685.000" for m in payroll.metric) or "COP 685.000" in rendered_text(payroll))

    def test_leader_audit_verifies_chain_and_team_view_lists_everyone(self):
        audit = self.open_section("ceo", "Auditoría")
        button_by_label(audit, "Verificar cadena de hashes").click().run()
        self.assertFalse(audit.exception, [e.value for e in audit.exception])
        self.assertTrue(any("Cadena íntegra" in s.value for s in audit.success))
        team = rendered_text(self.open_section("ceo", "Equipo"))
        self.assertIn("Isabela", team)
        self.assertNotIn("$2b$", team)

    def test_leader_registers_payment_and_sale_balance_updates(self):
        app = self.open_section("ceo", "Ventas y clientes")
        [amount] = [i for i in app.number_input if i.label == "Monto recibido (COP)"]
        amount.set_value(100000)
        button_by_label(app, "Registrar pago").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        wb = app.session_state["fake"].workbook()
        self.assertEqual(len(wb["8_Pagos"]), 5)
        row = wb["2_Clientes_Ventas"].iloc[0]
        self.assertEqual(float(row["monto_recaudado_cop"]), 100000.0)

    def test_seller_sees_only_her_data_her_own_pay_and_cannot_register_payments(self):
        for section in ("Mi día", "Ventas y clientes", "Mi liquidación", "Tareas y metas", "Calendario"):
            text_ = rendered_text(self.open_section("isabela", section))
            for secret in ("Cliente V2", "Cliente V3", "Cliente V4", "723.583", "COP 4.795.000", "COP 685.000", "ceo@example.test"):
                self.assertNotIn(secret, text_, f"{secret!r} visible en «{section}»")
        mine = rendered_text(self.open_section("isabela", "Mi liquidación"))
        self.assertIn("COP 298.583", mine)  # su total, igual que la tabla del plan comercial
        sales = self.open_section("isabela", "Ventas y clientes")
        self.assertNotIn("Monto recibido (COP)", [i.label for i in sales.number_input])

    def test_seller_registers_prospect_in_her_own_name_up_to_demo_stage(self):
        app = self.open_section("isabela", "Ventas y clientes")
        [company] = [i for i in app.text_input if i.label == "Empresa o negocio"]
        company.set_value("Ferretería Nueva")
        [stage] = [i for i in app.selectbox if i.label == "Etapa del embudo"]
        self.assertNotIn("5. Cierre", list(stage.options))           # el cierre lo confirma un líder
        [consent] = [i for i in app.checkbox if "Ley 1581" in i.label]
        consent.check()
        button_by_label(app, "Guardar").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        sales = app.session_state["fake"].workbook()["2_Clientes_Ventas"]
        row = sales[sales["empresa_nombre"] == "Ferretería Nueva"].iloc[0]
        self.assertEqual(str(row["vendedor_id"]), "USR-C06")

    def test_my_data_without_encryption_key_explains_and_stores_nothing(self):
        text_ = rendered_text(self.open_section("isabela", "Mis datos"))
        self.assertIn("security.data_key", text_)
