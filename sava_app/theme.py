"""Sistema de diseño de SAVA SOFTWARE: hoja de estilos y componentes visuales reutilizables.

Identidad tomada de la web oficial (sava-web): tipografía Inter con títulos pesados, azul de acento
#2563EB, fondos oscuros #0D1117 y claros #F6F8FB. Solo HTML/CSS: sin JavaScript ni dependencias extra.
"""
from html import escape

import streamlit as st

from sava_app.branding import LOGO_WHITE_PATH, MARK_WHITE_PATH, TAGLINE, data_uri

TOKENS = {
    "blue": "#2563EB", "blue_dark": "#1D4ED8", "ink": "#0F172A", "muted": "#64748B", "line": "#E2E8F0",
    "bg": "#F6F8FB", "dark": "#0D1117", "dark2": "#161B22", "green": "#16A34A", "amber": "#D97706",
    "red": "#DC2626", "violet": "#7C3AED",
}
PRIORITY_COLORS = {"Urgente": "#DC2626", "Alta": "#EA580C", "Media": "#2563EB", "Baja": "#64748B"}
STATE_COLORS = {"Pendiente": "#94A3B8", "En progreso": "#2563EB", "En revisión": "#D97706", "Completada": "#16A34A"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
:root { --blue:#2563EB; --blue-d:#1D4ED8; --ink:#0F172A; --muted:#64748B; --line:#E2E8F0; --bg:#F6F8FB; --dark:#0D1117; }
html, body, .stApp, [class*="css"], button, input, textarea, select { font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif !important; }
.stApp { background: var(--bg); color: var(--ink); }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
.block-container { max-width: 1320px; padding-top: 1.4rem; padding-bottom: 4rem; }

/* Tipografía */
h1, h2, h3, h4 { font-family: 'Inter', sans-serif !important; color: var(--ink); letter-spacing: -.025em; }
h2 { font-weight: 800 !important; font-size: 1.35rem !important; margin-top: .4rem; }
h3 { font-weight: 700 !important; font-size: 1.1rem !important; }
[data-testid="stCaptionContainer"], .stCaption { color: var(--muted); }

/* Encabezado de página */
.sv-head { display:flex; align-items:center; gap:16px; margin: 0 0 1.1rem 0; padding-bottom: 1rem; border-bottom: 1px solid var(--line); }
.sv-head .ico { width:48px; height:48px; border-radius:14px; display:grid; place-items:center; font-size:1.5rem;
  background: linear-gradient(135deg,#2563EB,#1D4ED8); box-shadow: 0 8px 20px rgba(37,99,235,.28); color:#fff; flex:none; }
.sv-head .kick { font-size:.72rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:var(--blue); margin:0; }
.sv-head h1 { font-size:1.9rem !important; font-weight:900 !important; margin:0 !important; padding:0 !important; line-height:1.1; letter-spacing:-.03em; }
.sv-head .sub { color:var(--muted); font-size:.95rem; margin:.15rem 0 0 0; }

/* Banner de bienvenida */
.sv-hero { position:relative; overflow:hidden; border-radius:22px; padding:30px 34px; margin-bottom:1.2rem; color:#fff;
  background: radial-gradient(1200px 400px at 90% -20%, rgba(59,130,246,.55), transparent 60%), linear-gradient(135deg,#0D1117 0%,#12203F 55%,#1D4ED8 130%);
  box-shadow: 0 18px 40px rgba(13,17,23,.25); }
.sv-hero .mark { position:absolute; right:-30px; bottom:-50px; width:260px; opacity:.10; }
.sv-hero .eyebrow { display:inline-block; font-size:.7rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; color:#BFD3FF;
  border:1px solid rgba(191,211,255,.35); background:rgba(255,255,255,.05); border-radius:999px; padding:6px 14px; margin-bottom:14px; }
.sv-hero h2 { color:#fff !important; font-size:2rem !important; font-weight:900 !important; margin:0 0 6px 0 !important; letter-spacing:-.03em; }
.sv-hero p { color:#CBD5E1; margin:0; font-size:1rem; max-width:640px; }
.sv-chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:16px; }
.sv-chip { font-size:.78rem; font-weight:600; padding:5px 12px; border-radius:999px; background:rgba(255,255,255,.1); color:#E2E8F0; border:1px solid rgba(255,255,255,.14); }

/* Métricas como tarjetas */
[data-testid="stMetric"] { background:#fff; border:1px solid var(--line); border-radius:16px; padding:16px 18px 14px 18px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 8px 24px rgba(15,23,42,.04); position:relative; overflow:hidden; transition: transform .18s ease, box-shadow .18s ease; }
[data-testid="stMetric"]:hover { transform: translateY(-2px); box-shadow: 0 1px 2px rgba(15,23,42,.05), 0 14px 30px rgba(37,99,235,.12); }
[data-testid="stMetric"]::before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background: var(--blue); }
[data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"]::before { background:#7C3AED; }
[data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"]::before { background:#16A34A; }
[data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"]::before { background:#D97706; }
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * { color:var(--muted); font-size:.72rem !important; font-weight:700; letter-spacing:.06em; text-transform:uppercase;
  white-space:normal !important; overflow:visible !important; text-overflow:clip !important; line-height:1.25; }
[data-testid="stMetricValue"] { font-size:1.55rem; font-weight:800; letter-spacing:-.03em; color:var(--ink); }
[data-testid="stMetricValue"] > div { white-space:normal; overflow:visible; text-overflow:clip; }

/* Botones */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, a[data-testid="stLinkButton"] {
  border-radius: 11px; font-weight:600; border:1px solid var(--line); background:#fff; color:var(--ink); padding:.5rem 1.1rem;
  transition: all .16s ease; box-shadow: 0 1px 2px rgba(15,23,42,.05); }
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover { border-color:var(--blue); color:var(--blue); transform:translateY(-1px); box-shadow:0 6px 16px rgba(37,99,235,.15); }
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"], .stFormSubmitButton > button {
  background: linear-gradient(135deg,#2563EB,#1D4ED8); color:#fff; border:none; box-shadow:0 8px 18px rgba(37,99,235,.30); }
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover { color:#fff; filter:brightness(1.07); box-shadow:0 12px 24px rgba(37,99,235,.38); }
.stButton > button:active, .stFormSubmitButton > button:active { transform: translateY(0); }

/* Campos */
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="textarea"], .stTextArea textarea, .stNumberInput input, .stDateInput input, .stTimeInput input {
  border-radius: 11px !important; }
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"]:focus-within > div { box-shadow: 0 0 0 3px rgba(37,99,235,.18) !important; border-color: var(--blue) !important; }
label, [data-testid="stWidgetLabel"] p { font-weight:600; color:#334155; font-size:.86rem; }

/* Pestañas */
[data-baseweb="tab-list"] { gap: 6px; border-bottom: 1px solid var(--line); }
button[data-baseweb="tab"] { font-weight:600; border-radius: 10px 10px 0 0; padding: 10px 16px; color: var(--muted); }
button[data-baseweb="tab"][aria-selected="true"] { color: var(--blue); }
[data-baseweb="tab-highlight"] { background-color: var(--blue) !important; height: 3px !important; border-radius: 3px; }

/* Contenedores, acordeones, alertas y tablas */
[data-testid="stVerticalBlockBorderWrapper"] { border-radius:16px; border-color: var(--line) !important; background:#fff; }
[data-testid="stExpander"] { border:1px solid var(--line); border-radius:14px; background:#fff; }
[data-testid="stAlert"] { border-radius: 14px; border: 1px solid var(--line); }
[data-testid="stDataFrame"] { border-radius: 14px; overflow:hidden; border:1px solid var(--line); box-shadow: 0 1px 2px rgba(15,23,42,.04); }
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p { font-size:.84rem; font-weight:600; color:#334155; margin:0 0 6px 0; }
[data-testid="stProgressBarTrack"] { height:10px !important; border-radius:999px !important; background:#E2E8F0 !important; overflow:hidden; }
[data-testid="stProgressBarTrack"] > div { border-radius:999px !important; background: linear-gradient(90deg,#2563EB,#7C3AED) !important; }
[data-testid="stProgress"] { margin-bottom: .5rem; }
hr { border-color: var(--line); }

/* Barra lateral oscura */
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0D1117 0%,#101828 100%); border-right: 1px solid #1F2937; }
[data-testid="stSidebar"] * { color:#CBD5E1; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color:#94A3B8; }
[data-testid="stSidebar"] .stButton > button { background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.12); color:#E2E8F0; box-shadow:none; width:100%; }
[data-testid="stSidebar"] .stButton > button:hover { background:rgba(37,99,235,.25); border-color:#3B82F6; color:#fff; box-shadow:none; }
[data-testid="stSidebar"] input { background:rgba(255,255,255,.06) !important; color:#fff !important; border:1px solid rgba(255,255,255,.12) !important; }
[data-testid="stSidebar"] input::placeholder { color:#64748B !important; }
[data-testid="stSidebar"] [data-baseweb="select"] input { color:#0F172A !important; background:transparent !important; border:none !important; }
[data-testid="stSidebar"] [data-testid="stImage"] { background:transparent; padding:0; }
.sv-side-logo { padding: 6px 4px 14px 4px; }
.sv-side-logo img { width: 170px; }
.sv-user { display:flex; align-items:center; gap:12px; padding:12px; border-radius:14px; background:rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.08); margin: 4px 0 14px 0; }
.sv-avatar { width:40px; height:40px; border-radius:12px; display:grid; place-items:center; font-weight:800; color:#fff; flex:none;
  background:linear-gradient(135deg,#2563EB,#7C3AED); }
.sv-user .n { color:#F8FAFC !important; font-weight:700; font-size:.92rem; line-height:1.2; }
.sv-user .r { color:#94A3B8 !important; font-size:.74rem; font-weight:600; letter-spacing:.04em; }
[data-testid="stSidebar"] [role="radiogroup"] { gap: 2px; }
[data-testid="stSidebar"] [role="radiogroup"] label { padding: 9px 12px; border-radius: 11px; width:100%; cursor:pointer; transition: background .15s ease; margin:0; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(255,255,255,.07); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child,
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child > div:first-child { display:none !important; }
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight:600; font-size:.92rem; color:#CBD5E1; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked), [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {
  background: linear-gradient(135deg,#2563EB,#1D4ED8); box-shadow:0 6px 16px rgba(37,99,235,.35); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p, [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color:#fff !important; }
[data-testid="stSidebar"] [data-baseweb="select"] * { color:#0F172A !important; }

/* Kanban */
.kb-col { display:flex; align-items:center; justify-content:space-between; padding:10px 14px; border-radius:12px; background:#fff; border:1px solid var(--line); margin-bottom:10px; font-weight:800; font-size:.86rem; letter-spacing:-.01em; }
.kb-col .count { font-size:.74rem; font-weight:800; padding:2px 9px; border-radius:999px; color:#fff; }
.kb-pill { display:inline-block; font-size:.68rem; font-weight:800; letter-spacing:.06em; text-transform:uppercase; padding:3px 9px; border-radius:999px; }
.kb-title { font-weight:700; font-size:.95rem; line-height:1.25; margin:6px 0 2px 0; color:var(--ink); }
.kb-meta { color:var(--muted); font-size:.78rem; }

/* Etiquetas y bloques */
.sv-badge { display:inline-flex; align-items:center; gap:6px; font-size:.76rem; font-weight:700; padding:4px 11px; border-radius:999px; }
.sv-kicker { font-size:.72rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:var(--blue); margin:.4rem 0 .2rem 0; }
.sv-section { display:flex; align-items:baseline; justify-content:space-between; margin: 1.3rem 0 .6rem 0; }
.sv-section h3 { margin:0 !important; font-size:1.05rem !important; font-weight:800 !important; }
.sv-section span { color: var(--muted); font-size:.8rem; }
.sv-foot { text-align:center; color:#94A3B8; font-size:.76rem; margin-top:3rem; }

/* Pantalla de acceso */
.sv-login-hero { position:relative; overflow:hidden; border-radius:26px; padding:46px 42px; color:#fff; min-height:520px;
  background: radial-gradient(900px 500px at 100% 0%, rgba(59,130,246,.6), transparent 60%), linear-gradient(145deg,#0D1117 0%,#12203F 60%,#1D4ED8 140%);
  box-shadow: 0 24px 60px rgba(13,17,23,.30); }
.sv-login-hero img.logo { width: 230px; margin-bottom: 38px; }
.sv-login-hero h2 { color:#fff !important; font-size:2.5rem !important; font-weight:900 !important; letter-spacing:-.03em; line-height:1.06; margin:0 0 16px 0 !important; }
.sv-login-hero p { color:#CBD5E1; font-size:1.02rem; max-width:430px; }
.sv-login-hero ul { list-style:none; padding:0; margin:26px 0 0 0; }
.sv-login-hero li { margin:12px 0; color:#E2E8F0; font-weight:500; display:flex; gap:10px; align-items:center; }
.sv-login-hero li::before { content:"✓"; display:grid; place-items:center; width:22px; height:22px; border-radius:50%; background:rgba(37,99,235,.55); font-size:.75rem; font-weight:800; flex:none; }
.sv-login-hero img.mark { position:absolute; right:-60px; bottom:-70px; width:340px; opacity:.09; }

@media (max-width: 800px) { .block-container { padding: 1rem .8rem; } .sv-hero { padding:22px 20px; } .sv-hero h2 { font-size:1.5rem !important; } .sv-login-hero { padding:30px 24px; min-height:0; } }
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


def badge(text_, color="#2563EB"):
    return (f'<span class="sv-badge" style="background:{color}1A;color:{color};border:1px solid {color}33">'
            f'{escape(text_)}</span>')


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
    color = STATE_COLORS.get(state, "#94A3B8")
    st.markdown(
        f'<div class="kb-col" style="border-top:4px solid {color}"><span>{escape(state)}</span>'
        f'<span class="count" style="background:{color}">{count}</span></div>', unsafe_allow_html=True)


def task_card_head(title, priority, meta=""):
    color = PRIORITY_COLORS.get(priority, "#64748B")
    st.markdown(
        f'<span class="kb-pill" style="background:{color}1A;color:{color}">{escape(priority)}</span>'
        f'<div class="kb-title">{escape(title)}</div><div class="kb-meta">{escape(meta)}</div>', unsafe_allow_html=True)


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
