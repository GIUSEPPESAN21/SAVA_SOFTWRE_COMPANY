"""Demostración LOCAL de SAVA SOFTWARE con datos ficticios: ``streamlit run demo_app.py``.

No se conecta a GitHub ni a Google y no guarda nada. NO es el punto de entrada de producción (``app.py``).
"""
import streamlit as st

from sava_app.auth import is_leader, resolve_user, scope_workbook
from sava_app.branding import BRAND_NAME, ICON_PATH
from sava_app.config import AppConfig
from sava_app.demo import DEMO_USERS, DemoStore, build_demo_workbook
from sava_app.insights import compute_live
from sava_app.schema import workbook_warnings
from sava_app.ui import Context
from sava_app.views import render_app

st.set_page_config(page_title=f"{BRAND_NAME} · Demostración", page_icon=str(ICON_PATH), layout="wide")

if "demo_store" not in st.session_state:
    st.session_state["demo_store"] = DemoStore(build_demo_workbook())
store = st.session_state["demo_store"]

st.sidebar.warning("MODO DEMOSTRACIÓN · datos ficticios · no se guarda nada")
_choices = list(DEMO_USERS)
_requested = st.query_params.get("persona", "0")
_index = int(_requested) if _requested.isdigit() and int(_requested) < len(_choices) else 0
persona = st.sidebar.selectbox("Ver como", _choices, index=_index)
user_id, _ = DEMO_USERS[persona]
raw = store.load()
user, _ = resolve_user(raw["1_Usuarios"], f"{user_id.lower()}@demo.invalid")
if user is None:
    user, _ = resolve_user(raw["1_Usuarios"], "ceo@demo.invalid")

config = AppConfig("demo", "demo", "demo", "demo.xlsx", "ceo@demo.invalid")
render_app(Context(
    store=store, user=user, data=scope_workbook(raw, user), config=config, invalidate=lambda: None,
    warnings=workbook_warnings(raw) if is_leader(user) else [], live=compute_live(raw, user),
), lambda: None)
