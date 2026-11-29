"""Sistema de diseño de SAVA SOFTWARE (azul marino ejecutivo): hoja de estilos y componentes visuales.

Identidad tomada de la web oficial: tipografía Inter con títulos pesados y azul rey de acento. Tema oscuro nativo
(``.streamlit/config.toml``) + CSS con variables para las piezas propias. Solo HTML/CSS: sin JavaScript.
"""
from html import escape

import streamlit as st

from sava_app.branding import LOGO_WHITE_PATH, MARK_WHITE_PATH, TAGLINE, data_uri

TOKENS = {
    "bg": "#0B1220", "card": "#111B2E", "card2": "#16233B", "line": "#223152", "ink": "#E6EDF7", "muted": "#8FA3C0",
    "blue": "#2F6BFF", "blue_dark": "#1D4ED8", "green": "#22C55E", "amber": "#F59E0B", "red": "#EF4444", "violet": "#8B5CF6",
}
PRIORITY_COLORS = {"Urgente": "#EF4444", "Alta": "#F97316", "Media": "#2F6BFF", "Baja": "#8FA3C0"}
STATE_COLORS = {"Pendiente": "#8FA3C0", "En progreso": "#2F6BFF", "En revisión": "#F59E0B", "Completada": "#22C55E"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
:root { --bg:#0B1220; --card:#111B2E; --card2:#16233B; --line:#223152; --ink:#E6EDF7; --muted:#8FA3C0; --blue:#2F6BFF; --blue-d:#1D4ED8;
        --green:#22C55E; --amber:#F59E0B; --red:#EF4444; --violet:#8B5CF6; }
html, body, .stApp, [class*="css"], button, input, textarea, select { font-family:'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif !important; }
.stApp { background: radial-gradient(1100px 520px at 85% -10%, rgba(47,107,255,.14), transparent 60%), var(--bg); color: var(--ink); }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
.block-container { max-width: 1360px; padding-top: 1.3rem; padding-bottom: 4rem; }

h1, h2, h3, h4 { color: var(--ink); letter-spacing: -.025em; }
h2 { font-weight: 800 !important; font-size: 1.35rem !important; }
h3 { font-weight: 700 !important; font-size: 1.1rem !important; }
[data-testid="stCaptionContainer"], .stCaption { color: var(--muted); }
a { color: #6EA0FF; }

/* Encabezado de página */
.sv-head { display:flex; align-items:center; gap:16px; margin:0 0 1.1rem 0; padding-bottom:1rem; border-bottom:1px solid var(--line); }
.sv-head .ico { width:50px; height:50px; border-radius:15px; display:grid; place-items:center; font-size:1.5rem; color:#fff; flex:none;
  background:linear-gradient(135deg,#2F6BFF,#1D4ED8); box-shadow:0 10px 26px rgba(47,107,255,.40); }
.sv-head .kick { font-size:.72rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:#6EA0FF; margin:0; }
.sv-head h1 { font-size:1.9rem !important; font-weight:900 !important; margin:0 !important; padding:0 !important; line-height:1.1; letter-spacing:-.03em; }
.sv-head .sub { color:var(--muted); font-size:.95rem; margin:.15rem 0 0 0; }

/* Banner */
.sv-hero { position:relative; overflow:hidden; border-radius:22px; padding:30px 34px; margin-bottom:1.2rem; color:#fff; border:1px solid rgba(110,160,255,.22);
  background:radial-gradient(1000px 380px at 92% -25%, rgba(47,107,255,.65), transparent 62%), linear-gradient(135deg,#0E1A33 0%,#12254A 60%,#1D4ED8 150%);
  box-shadow:0 20px 44px rgba(0,0,0,.40); }
.sv-hero .mark { position:absolute; right:-30px; bottom:-50px; width:260px; opacity:.10; }
.sv-hero .eyebrow { display:inline-block; font-size:.7rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; color:#BFD3FF;
  border:1px solid rgba(191,211,255,.35); background:rgba(255,255,255,.05); border-radius:999px; padding:6px 14px; margin-bottom:14px; }
.sv-hero h2 { color:#fff !important; font-size:2rem !important; font-weight:900 !important; margin:0 0 6px 0 !important; letter-spacing:-.03em; }
.sv-hero p { color:#CBD5E1; margin:0; font-size:1rem; max-width:660px; }
.sv-chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:16px; }
.sv-chip { font-size:.78rem; font-weight:600; padding:5px 12px; border-radius:999px; background:rgba(255,255,255,.10); color:#E2E8F0; border:1px solid rgba(255,255,255,.14); }

/* Tarjetas KPI (st.metric) */
[data-testid="stMetric"] { background:linear-gradient(180deg,var(--card2),var(--card)); border:1px solid var(--line); border-radius:16px; padding:16px 18px 14px 18px;
  box-shadow:0 1px 2px rgba(0,0,0,.25), 0 10px 28px rgba(0,0,0,.22); position:relative; overflow:hidden; transition:transform .18s ease, border-color .18s ease, box-shadow .18s ease; }
[data-testid="stMetric"]:hover { transform:translateY(-2px); border-color:rgba(47,107,255,.65); box-shadow:0 14px 34px rgba(47,107,255,.22); }
[data-testid="stMetric"]::before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background:var(--blue); }
[data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"]::before { background:var(--violet); }
[data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"]::before { background:var(--green); }
[data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"]::before { background:var(--amber); }
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * { color:var(--muted) !important; font-size:.72rem !important; font-weight:700; letter-spacing:.06em; text-transform:uppercase;
  white-space:normal !important; overflow:visible !important; text-overflow:clip !important; line-height:1.25; }
[data-testid="stMetricValue"] { font-size:1.55rem; font-weight:800; letter-spacing:-.03em; color:var(--ink); }
[data-testid="stMetricValue"] > div { white-space:normal; overflow:visible; text-overflow:clip; }

/* Botones */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, a[data-testid="stLinkButton"] {
  border-radius:11px; font-weight:600; border:1px solid var(--line); background:var(--card2); color:var(--ink); padding:.5rem 1.1rem; transition:all .16s ease; }
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover { border-color:var(--blue); color:#fff; transform:translateY(-1px); box-shadow:0 8px 20px rgba(47,107,255,.28); }
.stButton > button[kind="primary"], .stFormSubmitButton > button, .stDownloadButton > button[kind="primary"] {
  background:linear-gradient(135deg,#2F6BFF,#1D4ED8); color:#fff; border:none; box-shadow:0 10px 22px rgba(47,107,255,.38); }
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover { filter:brightness(1.1); box-shadow:0 14px 28px rgba(47,107,255,.5); }
.stButton > button:active { transform:translateY(0); }

/* Campos y pastillas */
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="textarea"], .stTextArea textarea, .stNumberInput input, .stDateInput input, .stTimeInput input { border-radius:11px !important; }
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"]:focus-within > div { box-shadow:0 0 0 3px rgba(47,107,255,.30) !important; border-color:var(--blue) !important; }
label, [data-testid="stWidgetLabel"] p { font-weight:600; color:#B7C5DD; font-size:.86rem; }
[data-testid="stPills"] button, [data-testid="stSegmentedControl"] button { border-radius:999px !important; font-weight:600; }

/* Pestañas */
[data-baseweb="tab-list"] { gap:6px; border-bottom:1px solid var(--line); }
button[data-baseweb="tab"] { font-weight:600; border-radius:10px 10px 0 0; padding:10px 16px; color:var(--muted); }
button[data-baseweb="tab"][aria-selected="true"] { color:#6EA0FF; }
[data-baseweb="tab-highlight"] { background-color:var(--blue) !important; height:3px !important; border-radius:3px; }

/* Contenedores, alertas, tablas, diálogos */
[data-testid="stVerticalBlockBorderWrapper"] { border-radius:16px; border-color:var(--line) !important; background:var(--card); }
[data-testid="stExpander"] { border:1px solid var(--line); border-radius:14px; background:var(--card); }
[data-testid="stAlert"] { border-radius:14px; border:1px solid var(--line); }
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { border-radius:14px; overflow:hidden; border:1px solid var(--line); box-shadow:0 8px 24px rgba(0,0,0,.25); }
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p { font-size:.84rem; font-weight:600; color:#B7C5DD; margin:0 0 6px 0; }
[data-testid="stProgressBarTrack"] { height:10px !important; border-radius:999px !important; background:#1B2A47 !important; overflow:hidden; }
[data-testid="stProgressBarTrack"] > div { border-radius:999px !important; background:linear-gradient(90deg,#2F6BFF,#8B5CF6) !important; }
[data-testid="stProgress"] { margin-bottom:.5rem; }
div[role="dialog"] { border-radius:20px !important; border:1px solid var(--line); }
hr { border-color:var(--line); }

/* Barra lateral */
[data-testid="stSidebar"] { background:linear-gradient(180deg,#080E1A 0%,#0B1424 100%); border-right:1px solid #16233B; }
[data-testid="stSidebar"] * { color:#CBD5E1; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color:#8FA3C0; }
[data-testid="stSidebar"] .stButton > button { background:rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.10); color:#E2E8F0; box-shadow:none; width:100%; }
[data-testid="stSidebar"] .stButton > button:hover { background:rgba(47,107,255,.25); border-color:#3B82F6; color:#fff; box-shadow:none; }
[data-testid="stSidebar"] input { background:rgba(255,255,255,.05) !important; color:#fff !important; border:1px solid rgba(255,255,255,.10) !important; }
[data-testid="stSidebar"] input::placeholder { color:#64748B !important; }
[data-testid="stSidebar"] [data-baseweb="select"] input { color:#E6EDF7 !important; background:transparent !important; border:none !important; }
[data-testid="stSidebar"] [data-testid="stImage"] { background:transparent; padding:0; }
.sv-side-logo { padding:6px 4px 14px 4px; }
.sv-side-logo img { width:170px; }
.sv-user { display:flex; align-items:center; gap:12px; padding:12px; border-radius:14px; background:rgba(255,255,255,.04); border:1px solid rgba(255,255,255,.07); margin:4px 0 14px 0; }
.sv-avatar { width:40px; height:40px; border-radius:12px; display:grid; place-items:center; font-weight:800; color:#fff; flex:none; background:linear-gradient(135deg,#2F6BFF,#8B5CF6); }
.sv-user .n { color:#F8FAFC !important; font-weight:700; font-size:.92rem; line-height:1.2; }
.sv-user .r { color:#8FA3C0 !important; font-size:.74rem; font-weight:600; letter-spacing:.04em; }
[data-testid="stSidebar"] [role="radiogroup"] { gap:2px; }
[data-testid="stSidebar"] [role="radiogroup"] label { padding:9px 12px; border-radius:11px; width:100%; cursor:pointer; transition:background .15s ease; margin:0; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background:rgba(255,255,255,.06); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child,
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child > div:first-child { display:none !important; }
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight:600; font-size:.92rem; color:#CBD5E1; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked), [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {
  background:linear-gradient(135deg,#2F6BFF,#1D4ED8); box-shadow:0 8px 18px rgba(47,107,255,.40); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p, [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color:#fff !important; }

/* Kanban y tarjetas de trabajo */
.kb-col { display:flex; align-items:center; justify-content:space-between; padding:10px 14px; border-radius:12px; background:var(--card); border:1px solid var(--line); margin-bottom:10px; font-weight:800; font-size:.86rem; }
.kb-col .count { font-size:.74rem; font-weight:800; padding:2px 9px; border-radius:999px; color:#fff; }
.kb-pill { display:inline-block; font-size:.68rem; font-weight:800; letter-spacing:.06em; text-transform:uppercase; padding:3px 9px; border-radius:999px; }
.kb-title { font-weight:700; font-size:.95rem; line-height:1.25; margin:6px 0 2px 0; color:var(--ink); }
.kb-meta { color:var(--muted); font-size:.78rem; }

/* Tarjetas de embudo / alertas inteligentes */
.sv-card { background:linear-gradient(180deg,var(--card2),var(--card)); border:1px solid var(--line); border-radius:16px; padding:14px 16px; margin-bottom:10px; }
.sv-card .t { font-weight:800; font-size:.95rem; letter-spacing:-.01em; color:var(--ink); }
.sv-card .m { color:var(--muted); font-size:.8rem; margin-top:2px; }
.sv-card .v { font-weight:800; color:#fff; margin-top:6px; }
.sv-alert { display:flex; gap:12px; align-items:flex-start; padding:12px 14px; border-radius:14px; border:1px solid var(--line); background:var(--card); margin-bottom:8px; }
.sv-alert .dot { width:10px; height:10px; border-radius:50%; margin-top:6px; flex:none; }
.sv-alert .tx { font-size:.9rem; color:var(--ink); }
.sv-alert .sub { color:var(--muted); font-size:.78rem; }
.sv-step { display:flex; gap:8px; margin:0 0 14px 0; }
.sv-step span { flex:1; height:6px; border-radius:999px; background:#1B2A47; }
.sv-step span.on { background:linear-gradient(90deg,#2F6BFF,#8B5CF6); }

.sv-badge { display:inline-flex; align-items:center; gap:6px; font-size:.76rem; font-weight:700; padding:4px 11px; border-radius:999px; }
.sv-section { display:flex; align-items:baseline; justify-content:space-between; margin:1.3rem 0 .6rem 0; }
.sv-section h3 { margin:0 !important; font-size:1.05rem !important; font-weight:800 !important; }
.sv-section span { color:var(--muted); font-size:.8rem; }
.sv-foot { text-align:center; color:#5C7094; font-size:.76rem; margin-top:3rem; }

/* Pantalla de acceso */
.sv-login-hero { position:relative; overflow:hidden; border-radius:26px; padding:46px 42px; color:#fff; min-height:520px; border:1px solid rgba(110,160,255,.22);
  background:radial-gradient(900px 500px at 100% 0%, rgba(47,107,255,.65), transparent 60%), linear-gradient(145deg,#0B1428 0%,#12254A 60%,#1D4ED8 150%);
  box-shadow:0 26px 64px rgba(0,0,0,.45); }
.sv-login-hero img.logo { width:230px; margin-bottom:38px; }
.sv-login-hero h2 { color:#fff !important; font-size:2.5rem !important; font-weight:900 !important; letter-spacing:-.03em; line-height:1.06; margin:0 0 16px 0 !important; }
.sv-login-hero p { color:#CBD5E1; font-size:1.02rem; max-width:430px; }
.sv-login-hero ul { list-style:none; padding:0; margin:26px 0 0 0; }
.sv-login-hero li { margin:12px 0; color:#E2E8F0; font-weight:500; display:flex; gap:10px; align-items:center; }
.sv-login-hero li::before { content:"✓"; display:grid; place-items:center; width:22px; height:22px; border-radius:50%; background:rgba(47,107,255,.6); font-size:.75rem; font-weight:800; flex:none; }
.sv-login-hero img.mark { position:absolute; right:-60px; bottom:-70px; width:340px; opacity:.09; }
.sv-kicker { font-size:.72rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:#6EA0FF; margin:.4rem 0 .2rem 0; }

@media (max-width:800px) { .block-container { padding:1rem .8rem; } .sv-hero { padding:22px 20px; } .sv-hero h2 { font-size:1.5rem !important; } .sv-login-hero { padding:30px 24px; min-height:0; } }
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


def initials(name):
    parts = [p for p in (name or "").split() if p]
    return ("".join(p[0] for p in parts[:2]) or "S").upper()


def page_header(icon, kicker, title, subtitle=""):
    sub = f'<p class="sub">{escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f'<div class="sv-head"><div class="ico">{icon}</div><div><p class="kick">{escape(kicker)}</p>'
        f'<h1>{escape(title)}</h1>{sub}</div></div>', unsafe_allow_html=True)


def hero(eyebrow, title, subtitle, chips=()):
    mark = data_uri(MARK_WHITE_PATH)
    chip_html = "".join(f'<span class="sv-chip">{escape(c)}</span>' for c in chips)
    st.markdown(
        f'<div class="sv-hero"><img class="mark" src="{mark}" alt=""><span class="eyebrow">{escape(eyebrow)}</span>'
        f'<h2>{escape(title)}</h2><p>{escape(subtitle)}</p><div class="sv-chips">{chip_html}</div></div>', unsafe_allow_html=True)


def badge(text_, color="#2F6BFF"):
    return (f'<span class="sv-badge" style="background:{color}22;color:{color};border:1px solid {color}44">{escape(text_)}</span>')


def section(title, note=""):
    right = f"<span>{escape(note)}</span>" if note else ""
    st.markdown(f'<div class="sv-section"><h3>{escape(title)}</h3>{right}</div>', unsafe_allow_html=True)


def sidebar_brand(name, role_label):
    logo = data_uri(LOGO_WHITE_PATH)
    st.markdown(
        f'<div class="sv-side-logo"><img src="{logo}" alt="SAVA SOFTWARE"></div>'
        f'<div class="sv-user"><div class="sv-avatar">{escape(initials(name))}</div>'
        f'<div><div class="n">{escape(name)}</div><div class="r">{escape(role_label)}</div></div></div>', unsafe_allow_html=True)


def kanban_header(state, count):
    color = STATE_COLORS.get(state, "#8FA3C0")
    st.markdown(
        f'<div class="kb-col" style="border-top:4px solid {color}"><span>{escape(state)}</span>'
        f'<span class="count" style="background:{color}">{count}</span></div>', unsafe_allow_html=True)


def task_card_head(title, priority, meta=""):
    color = PRIORITY_COLORS.get(priority, "#8FA3C0")
    st.markdown(
        f'<span class="kb-pill" style="background:{color}22;color:{color}">{escape(priority)}</span>'
        f'<div class="kb-title">{escape(title)}</div><div class="kb-meta">{escape(meta)}</div>', unsafe_allow_html=True)


def info_card(title, meta="", value="", accent="#2F6BFF"):
    st.markdown(
        f'<div class="sv-card" style="border-left:4px solid {accent}"><div class="t">{escape(title)}</div>'
        f'<div class="m">{escape(meta)}</div>' + (f'<div class="v">{escape(value)}</div>' if value else "") + "</div>", unsafe_allow_html=True)


ALERT_COLORS = {"error": "#EF4444", "warning": "#F59E0B", "info": "#2F6BFF", "success": "#22C55E"}


def alert_card(level, text_, sub=""):
    color = ALERT_COLORS.get(level, "#2F6BFF")
    extra = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    st.markdown(f'<div class="sv-alert"><span class="dot" style="background:{color};box-shadow:0 0 10px {color}"></span>'
                f'<div><div class="tx">{escape(text_)}</div>{extra}</div></div>', unsafe_allow_html=True)


def stepper(current, total):
    bars = "".join(f'<span class="{"on" if i < current else ""}"></span>' for i in range(total))
    st.markdown(f'<div class="sv-step">{bars}</div>', unsafe_allow_html=True)


def login_hero(headline=None):
    logo, mark = data_uri(LOGO_WHITE_PATH), data_uri(MARK_WHITE_PATH)
    st.markdown(
        f'<div class="sv-login-hero"><img class="logo" src="{logo}" alt="SAVA SOFTWARE"><img class="mark" src="{mark}" alt="">'
        f'<h2>{escape(headline or TAGLINE)}</h2>'
        f'<p>Tu espacio de trabajo: ventas, equipo, metas y liquidación en un solo lugar.</p>'
        f'<ul><li>Embudo de ventas y propuestas en minutos</li><li>Metas, comisiones y pagos claros para todo el equipo</li>'
        f'<li>Datos protegidos y trazabilidad de cada cambio</li></ul></div>', unsafe_allow_html=True)


def footer():
    st.markdown('<div class="sv-foot">SAVA SOFTWARE · Buga, Valle del Cauca · Hecho a la medida de tu negocio</div>', unsafe_allow_html=True)
