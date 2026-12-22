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


# Secciones que ahora viven dentro de otra (menú más corto): sección -> (sección nueva, vista elegida)
MOVED = {"Auditoría": ("Administración", {"adm_view": "Auditoría"}), "Mis datos": ("Mi cuenta", {"acct_view": "Mis datos"}),
         "Mi liquidación": ("Mi cuenta", {"acct_view": "Mi pago"}), "Calendario": ("Tareas y agenda", {"ag_view": "Calendario"})}


def resolve_section(section, views):
    target, extra = MOVED.get(section, (section, {}))
    return target, {**extra, **(views or {})}


class ViewSmokeTests(unittest.TestCase):
    SECTIONS_EMPLOYEE = ("Mi día", "Ventas y clientes", "Tareas y agenda", "Documentos", "Mi cuenta")
    SECTIONS_LEADER = ("Centro de mando", "Ventas y clientes", "Tareas y agenda", "Documentos", "Liquidación", "Equipo", "Administración")

    def open_section(self, role, section, views=None):
        section, views = resolve_section(section, views)
        app = AppTest.from_function(render_section, args=(role, section), default_timeout=30)
        for key, value in views.items():
            app.session_state[key] = value
        app.run()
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
        admin = rendered_text(self.open_section("lider", "Administración", {"adm_view": "Diagnóstico y respaldo"}))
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

    def open_section(self, role, section, views=None):
        section, views = resolve_section(section, views)
        app = AppTest.from_function(render_section, args=(role, section), default_timeout=30)
        for key, value in views.items():
            app.session_state[key] = value
        app.run()
        app.sidebar.radio[0].set_value(section).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def audit_actions(self, app):
        log = app.session_state["fake"].workbook()["7_Log_Trazabilidad"]
        return [str(value) for value in log["accion"]]

    def test_audit_activity_by_person_opens_without_visiting_the_log_first(self):
        # «Actividad por persona» usaba los nombres que solo se calculaban en «Bitácora» (NameError en la app publicada).
        app = self.open_section("lider", "Administración")
        button_by_label(app, "Actualizar lista de precios").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        app.session_state["adm_view"] = "Auditoría"
        app.session_state["aud_view"] = "Actividad por persona"
        app.run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertNotIn("Sin actividad reciente", rendered_text(app))

    def test_employee_saves_only_own_goals_and_audit_is_written(self):
        app = self.open_section("empleado", "Tareas y agenda", {"ag_view": "Metas"})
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

    # Crear tarea, reunión y prospecto ocurre en diálogos (st.dialog): AppTest no puede manejar sus widgets,
    # así que se prueba la misma lógica que ejecutan (actions/pipeline) contra el GitHub falso.
    def domain_store(self):
        from support import FakeGitHub, make_store, serialized_sample
        fake = FakeGitHub(serialized_sample())
        return fake, make_store(fake)

    def audit_of(self, fake):
        return [str(value) for value in fake.workbook()["7_Log_Trazabilidad"]["accion"]]

    def test_leader_creates_task_and_it_is_persisted_with_audit(self):
        from datetime import date
        from sava_app import actions
        from support import LEADER
        fake, store = self.domain_store()
        actions.create_task(store, LEADER, {"id": "TSK-NEW", "titulo": "Preparar demo del lunes", "asignado_a_id": "USR-L1", "fecha_limite": date(2026, 12, 21)})
        tasks = fake.workbook()["3_Tareas"]
        row = tasks[tasks["titulo"] == "Preparar demo del lunes"].iloc[0]
        self.assertEqual((row["estado"], row["asignado_a_id"], row["creado_por_id"]), ("Pendiente", "USR-L1", "USR-L1"))
        self.assertIn("crear tarea", self.audit_of(fake))

    def test_employee_schedules_own_private_meeting_and_leader_can_see_it(self):
        from datetime import datetime
        from sava_app import actions
        from sava_app.auth import AccessError, can_view_event
        from support import EMP1, LEADER
        fake, store = self.domain_store()
        actions.create_event(store, EMP1, {"id": "EVT-PRIV", "tipo": "Privada Interna", "titulo": "Charla privada de prueba",
                                           "responsable_id": "USR-E1", "inicio": datetime(2026, 12, 21, 10, 0)})
        events = fake.workbook()["6_Calendario_Eventos"]
        row = events[events["titulo"] == "Charla privada de prueba"].iloc[0]
        self.assertEqual((row["responsable_id"], row["tipo_evento"], row["estado"]), ("USR-E1", "Privada Interna", "Programada"))
        self.assertIn("agendar reunión", self.audit_of(fake))
        self.assertTrue(can_view_event(row, LEADER))
        with self.assertRaises(AccessError):  # nadie agenda a nombre de otra persona
            actions.create_event(store, EMP1, {"id": "EVT-X", "tipo": "Privada Interna", "titulo": "x", "responsable_id": "USR-L1",
                                               "inicio": datetime(2026, 12, 21, 11, 0)})

    def test_leader_registers_sale_only_with_data_consent_then_persists(self):
        from datetime import date
        from sava_app import pipeline
        from sava_app.data import DataError
        from support import LEADER
        from support import FakeGitHub, make_store, sample_workbook
        from sava_app.data import append_unique
        from sava_app.schema import serialize_workbook
        workbook = sample_workbook()
        with self.assertRaisesRegex(DataError, "Falta el precio de lista"):  # sin lista de precios no se guarda una venta en $0
            fake0 = FakeGitHub(serialize_workbook(workbook))
            pipeline.submit_prospect(make_store(fake0), LEADER, {"venta_id": "VTA-0", "empresa_nombre": "X", "producto": "SAVA Stock (Suscripción)",
                                                                   "vendedor_id": "USR-L1", "consentimiento": True}, today=date(2026, 12, 20))
        for key, value in (("precio.stock_suscripcion_cop", "950000"), ("precio.setup_cop", "400000")):
            workbook["0_Parametros"] = append_unique(workbook["0_Parametros"], "clave", {"clave": key, "valor": value, "descripcion": "precio"})
        fake = FakeGitHub(serialize_workbook(workbook))
        store = make_store(fake)
        data = {"venta_id": "VTA-NEW1", "empresa_nombre": "Negocio Nuevo", "segmento": "Pyme (<=10 empleados)", "calificacion": [True, True, True, True],
                "producto": "SAVA Stock (Suscripción)", "incluye_setup": False, "incluye_care": False, "vendedor_id": "USR-L1", "consentimiento": False}
        with self.assertRaisesRegex(DataError, "Ley 1581"):
            pipeline.submit_prospect(store, LEADER, data, today=date(2026, 12, 20))
        self.assertNotIn("Negocio Nuevo", [str(v) for v in fake.workbook()["2_Clientes_Ventas"]["empresa_nombre"]])  # sin consentimiento: no se guarda
        pipeline.submit_prospect(store, LEADER, data | {"consentimiento": True}, today=date(2026, 12, 20))
        row = fake.workbook()["2_Clientes_Ventas"].query("empresa_nombre == 'Negocio Nuevo'").iloc[0]
        self.assertTrue(row["autorizacion_datos_1581"])
        self.assertTrue(str(row["venta_id"]).startswith("VTA-"))
        self.assertEqual(float(row["valor_unico_cop"]), 950000.0)  # precio oficial, calculado solo

    def test_sales_view_offers_dialog_entry_points_and_quick_actions(self):
        app = self.open_section("lider", "Ventas y clientes", {"sv_view": "Tablero"})
        labels = [item.label for item in app.button]
        self.assertIn(":material/point_of_sale: Nueva venta", labels)
        self.assertIn(":material/person_add: Nuevo prospecto", labels)
        money = self.open_section("lider", "Ventas y clientes", {"sv_view": "Dinero"})
        self.assertIn("Registrar pago", [item.label for item in money.button])
        calendar = self.open_section("lider", "Calendario")
        self.assertIn(":material/add: Nueva con detalle", [item.label for item in calendar.button])

    def test_employee_moves_own_card_and_cannot_see_authorize_extra_hours(self):
        app = self.open_section("empleado", "Tareas y agenda", {"ag_view": "Tablero"})
        self.assertNotIn("Hora extra autorizada", [item.label for item in app.checkbox])
        self.assertEqual([b.key for b in app.button if str(b.key).startswith("kb-next-")], ["kb-next-TSK-1"])  # solo su tarjeta
        for _ in range(3):  # Pendiente -> En progreso -> En revisión -> Completada
            if app.button(key="kb-next-TSK-1").label == "Completar":
                break
            app.button(key="kb-next-TSK-1").click().run()
        app.button(key="kb-next-TSK-1").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        tasks = app.session_state["fake"].workbook()["3_Tareas"]
        row = tasks[tasks["tarea_id"] == "TSK-1"].iloc[0]
        self.assertEqual(row["estado"], "Completada")
        self.assertTrue(str(row["fecha_completada"]))
        self.assertEqual(tasks[tasks["tarea_id"] == "TSK-2"].iloc[0]["estado"], "Pendiente")

    def test_leader_loads_base_parameters_once_and_idempotently(self):
        app = self.open_section("lider", "Administración")
        button_by_label(app, "Cargar parámetros base").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        params = app.session_state["fake"].workbook()["0_Parametros"]
        keys = [str(k) for k in params["clave"]]
        self.assertEqual(keys.count("tope.uvt_cantidad"), 1)
        self.assertEqual(keys.count("precio.care_mensual_cop"), 1)  # el existente no se duplica ni se pisa
        self.assertEqual(str(params[params["clave"] == "precio.care_mensual_cop"].iloc[0]["valor"]), "85000")

    def test_every_tab_of_every_section_renders_without_errors(self):
        """Recorre todas las pestañas de cada sección (dirección y equipo): ninguna puede romper la app."""
        tabs = {
            "Centro de mando": {"cc_view": ("Hoy", "Avance del mes")},
            "Ventas y clientes": {"sv_view": ("Clientes", "Tablero", "WhatsApp", "Dinero", "Precios")},
            "Tareas y agenda": {"ag_view": ("Por hacer", "Calendario", "Tablero", "Metas")},
            "Equipo": {},
            "Administración": {"adm_view": ("Parámetros y precios", "Metas del equipo", "Diagnóstico y respaldo", "Auditoría"),
                               "aud_view": ("Bitácora", "Actividad por persona", "Integridad")},
            "Documentos": {}, "Liquidación": {},
        }
        for section, switches in tabs.items():
            combos = [{}] + [{key: value} for key, values in switches.items() for value in values]
            for state in combos:
                app = self.open_section("lider", section, state)
                self.assertFalse(app.exception, (section, state, [e.value for e in app.exception]))
        for section, state in (("Mi día", {}), ("Ventas y clientes", {"sv_view": "Tablero"}),
                               ("Ventas y clientes", {"sv_view": "Precios"}), ("Mi cuenta", {"acct_view": "Mi pago"}),
                               ("Mi cuenta", {"acct_view": "Mis datos"}), ("Tareas y agenda", {"ag_view": "Metas"})):
            app = self.open_section("valeria", section, state)
            self.assertFalse(app.exception, (section, state, [e.value for e in app.exception]))

    def test_leader_updates_price_list_to_the_current_plan_in_one_click(self):
        app = self.open_section("lider", "Administración")
        button_by_label(app, "Actualizar lista de precios").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        params = app.session_state["fake"].workbook()["0_Parametros"]
        values = {str(k): str(v) for k, v in zip(params["clave"], params["valor"])}
        self.assertEqual((values["precio.care_mensual_cop"], values["precio.basic_cop"], values["precio.nfc_promo_par_cop"]),
                         ("90000", "350000", "70000"))
        self.assertEqual(list(params["clave"]).count("precio.care_mensual_cop"), 1)


def render_december(user_key, section):
    """Escenario de diciembre con 6 contratistas de prueba, 4 ventas y pagos, con la fecha fijada al 20/12/2026."""
    from datetime import date
    import streamlit as st
    from unittest.mock import patch
    from sava_app import ui, views, views_agenda, views_home, views_master, views_sales
    from sava_app.auth import is_leader, scope_workbook
    from sava_app.config import AppConfig
    from sava_app.insights import compute_live
    from sava_app.schema import workbook_warnings
    from sava_app.ui import Context
    from support import make_store
    from test_master_features import december_store

    users = {"ceo": {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""},
             "valeria": {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": ""}}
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
            patch.object(views_sales, "today", return_value=fixed), patch.object(views_agenda, "today", return_value=fixed):
        views.render_app(context, lambda: None)


class DecemberScenarioTests(unittest.TestCase):
    def open_section(self, user_key, section, views=None):
        section, views = resolve_section(section, views)
        app = AppTest.from_function(render_december, args=(user_key, section), default_timeout=40)
        for key, value in views.items():
            app.session_state[key] = value
        app.run()
        app.sidebar.radio[0].set_value(section).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def test_leader_command_center_and_payroll_show_the_plan_numbers(self):
        center = rendered_text(self.open_section("ceo", "Centro de mando"))
        self.assertIn("$ 6.850.000", center)           # ventas del mes = meta de diciembre
        payroll = self.open_section("ceo", "Liquidación")
        # 6 contratistas de prueba: equipo $3.760.000, reserva $1.020.000; Joseph 75 % de $2.070.000
        self.assertIn("$ 1.552.500", rendered_text(payroll))
        self.assertTrue(any(str(m.value) == "$ 685.000" for m in payroll.metric) or "$ 685.000" in rendered_text(payroll))

    def test_leader_sales_cash_view_and_catalog_render_with_brand_and_prices(self):
        cash = self.open_section("ceo", "Ventas y clientes", {"sv_view": "Dinero"})
        labels = [m.label for m in cash.metric]
        self.assertIn("Recibido hoy", labels)
        self.assertIn("Por cobrar", labels)
        self.assertIn("Nueva venta", " ".join(b.label for b in cash.button))
        shop = rendered_text(self.open_section("ceo", "Ventas y clientes", {"sv_view": "Precios"}))
        for expected in ("SAVA Basic", "SAVA Stock · suscripción", "Combinaciones frecuentes", "SAVA NFC", "no emite factura electrónica"):
            self.assertIn(expected, shop)
        employee = self.open_section("valeria", "Ventas y clientes", {"sv_view": "Precios"})
        self.assertNotIn("Vender este plan", " ".join(b.label for b in employee.button))  # registrar dinero es solo de la dirección

    def test_leader_audit_verifies_chain_and_team_view_lists_everyone(self):
        audit = self.open_section("ceo", "Auditoría", {"aud_view": "Integridad"})
        button_by_label(audit, "Verificar cadena de hashes").click().run()
        self.assertFalse(audit.exception, [e.value for e in audit.exception])
        self.assertTrue(any("Cadena íntegra" in s.value for s in audit.success))
        team = rendered_text(self.open_section("ceo", "Equipo"))
        self.assertIn("Valeria", team)
        self.assertNotIn("$2b$", team)

    def test_goals_show_pace_and_what_is_left_per_business_day(self):
        # Valeria: 15 contactos en diciembre y 0 reportados al domingo 20 -> atrasada; quedan 8 días hábiles (el 25 es festivo).
        mine = rendered_text(self.open_section("valeria", "Mi día"))
        self.assertIn("Atrasada", mine)
        self.assertIn("Faltan 15 · 2 por día hábil", mine)
        center = rendered_text(self.open_section("ceo", "Centro de mando", {"cc_view": "Avance del mes"}))
        self.assertIn("1 atrasada", center)
        self.assertIn("Valeria", center)

    def test_leader_registers_payment_and_sale_balance_updates(self):
        from datetime import date
        from sava_app import actions
        from support import make_store
        from test_master_features import december_store
        fake, _ = december_store()
        store = make_store(fake)
        ceo = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}
        before = len(fake.workbook()["8_Pagos"])
        actions.register_payment(store, ceo, {"id": "PAG-X", "venta_id": "V1", "concepto": "Entrada suscripción", "monto": 100000, "fecha": date(2026, 12, 20)})
        wb = fake.workbook()
        self.assertEqual(len(wb["8_Pagos"]), before + 1)
        sale = wb["2_Clientes_Ventas"].query("venta_id == 'V1'").iloc[0]
        self.assertGreaterEqual(float(sale["monto_recaudado_cop"]), 100000.0)

    def test_seller_sees_only_her_data_her_own_pay_and_cannot_register_payments(self):
        for section in ("Mi día", "Ventas y clientes", "Mi liquidación", "Tareas y agenda", "Calendario"):
            text_ = rendered_text(self.open_section("valeria", section))
            for secret in ("Cliente V2", "Cliente V3", "Cliente V4", "912.500", "$ 1.552.500", "$ 685.000", "ceo@example.test"):
                self.assertNotIn(secret, text_, f"{secret!r} visible en «{section}»")
        mine = rendered_text(self.open_section("valeria", "Mi liquidación"))
        self.assertIn("$ 607.500", mine)  # $170.000 + 10 % de $950.000 + 5 % de $6.850.000
        sales = self.open_section("valeria", "Ventas y clientes")
        self.assertNotIn("Monto recibido (COP)", [i.label for i in sales.number_input])

    def test_seller_registers_prospect_in_her_own_name_and_cannot_close(self):
        from datetime import date
        from sava_app import pipeline
        from sava_app.auth import AccessError
        from support import make_store
        from test_master_features import december_store
        fake, _ = december_store()
        store = make_store(fake)
        valeria = {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": ""}
        data = {"venta_id": "VTA-FN", "empresa_nombre": "Ferretería Nueva", "segmento": "Pyme (<=10 empleados)", "calificacion": [True, True, True, True],
                "producto": "SAVA Stock (Suscripción)", "incluye_setup": False, "incluye_care": False, "vendedor_id": "USR-C06", "consentimiento": True}
        pipeline.submit_prospect(store, valeria, data, today=date(2026, 12, 20))
        sales = fake.workbook()["2_Clientes_Ventas"]
        row = sales[sales["empresa_nombre"] == "Ferretería Nueva"].iloc[0]
        self.assertEqual(str(row["vendedor_id"]), "USR-C06")
        self.assertNotIn("cerrar", pipeline.available_actions(row, False))   # el cierre lo confirma un líder
        with self.assertRaises(AccessError):
            pipeline.advance_sale(store, valeria, "VTA-FN", "cerrar", date(2026, 12, 20), {})

    def test_my_data_without_encryption_key_explains_and_stores_nothing(self):
        text_ = rendered_text(self.open_section("valeria", "Mis datos"))
        self.assertIn("security.data_key", text_)
