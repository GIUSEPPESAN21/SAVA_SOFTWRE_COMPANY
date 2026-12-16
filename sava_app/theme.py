"""Sistema de diseño de SAVA SOFTWARE: tema claro con el azul marino de la marca, tarjetas blancas y barra lateral grafito.

Colores de marca: azul marino SAVA ``#1E3660`` (títulos del brochure 2026) y grafito ``#18202A`` (logo y colibrí).

Tokens, tarjetas con borde redondeado, pastillas de estado, títulos de sección y accesos rápidos con la marca
de SAVA. Todo color sale de un token. Solo HTML/CSS: sin JavaScript.
Las funciones ``*_html`` son puras (devuelven texto escapado) y se prueban sin Streamlit.
"""
import re
from html import escape

import streamlit as st

from sava_app.branding import INSTAGRAM, LEMA, LOGO_WHITE_PATH, MARK_WHITE_PATH, TAGLINE, WEB, WHATSAPP, data_uri

BRAND = {"navy": "#1E3660", "ink": "#18202A", "navy_light": "#3A5D99", "soft": "#E7ECF5"}

# tono -> (texto, fondo, borde, sólido)
TONES = {
    "info": ("#1E3660", "#E7ECF5", "#C9D3E6", "#1E3660"),
    "success": ("#14532D", "#E3F6EA", "#B7E2C6", "#16A34A"),
    "warning": ("#7A4B00", "#FFF4D6", "#F5DE9C", "#F59E0B"),
    "danger": ("#991B1B", "#FDECEC", "#F5C2C2", "#DC2626"),
    "neutral": ("#475569", "#EEF2F7", "#D8E0EB", "#64748B"),
    "violet": ("#5B21B6", "#F0E9FE", "#D9C8FA", "#7C3AED"),
    "teal": ("#0F5F59", "#DDF5F1", "#AEE3DB", "#0D9488"),
    "orange": ("#9A3412", "#FFEBDD", "#F8CDAE", "#EA580C"),
    "pink": ("#9D174D", "#FCE7F3", "#F5BFD8", "#DB2777"),
}
PRIORITY_TONES = {"Urgente": "danger", "Alta": "orange", "Media": "info", "Baja": "neutral"}
STATE_TONES = {"Pendiente": "neutral", "En progreso": "info", "En revisión": "warning", "Completada": "success"}
PRIORITY_COLORS = {k: TONES[v][3] for k, v in PRIORITY_TONES.items()}
STATE_COLORS = {k: TONES[v][3] for k, v in STATE_TONES.items()}
ALERT_TONES = {"error": "danger", "warning": "warning", "info": "info", "success": "success"}
ALERT_COLORS = {k: TONES[v][3] for k, v in ALERT_TONES.items()}
AVATAR_COLORS = ("#1E3660", "#7C3AED", "#0D9488", "#EA580C", "#DB2777", "#0891B2", "#65A30D", "#B45309")

ICONS = {"📭": "inbox", "✅": "task_alt", "🗓️": "event", "🎯": "flag", "💰": "payments", "🛡️": "shield", "🔎": "search",
         "🕘": "history", "🎉": "celebration"}


def icon_html(icon):
    """Ícono Material Symbols a partir de su nombre (o de un emoji heredado); cualquier otro texto se escapa."""
    name = ICONS.get(icon, icon) or ""
    return f'<span class="msi" aria-hidden="true">{name}</span>' if re.fullmatch(r"[a-z0-9_]+", name) else escape(name)


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,400,0..1,0&display=block');
:root {
  --bg:#F3F6FC; --surface:#FFFFFF; --surface2:#F7F9FD; --hover:#EEF3FC; --line:#E1E7F2; --line2:#CBD5E6;
  --ink:#0E1A33; --muted:#5B6B87; --faint:#62718D;
  --blue:#1E3660; --blue-d:#142846; --blue-m:#3A5D99; --navy:#18202A; --soft:#E7ECF5; --ring:rgba(30,54,96,.22);
  --gold:#F5B301; --green:#16A34A; --amber:#F59E0B; --red:#DC2626; --violet:#7C3AED; --teal:#0D9488;
  --r:12px; --r-lg:16px; --r-xl:20px;
  --sh-xs:0 1px 2px rgba(14,26,51,.06); --sh-sm:0 1px 2px rgba(14,26,51,.05), 0 4px 14px rgba(14,26,51,.06);
  --sh:0 4px 10px rgba(14,26,51,.05), 0 16px 34px -12px rgba(14,26,51,.16); --sh-blue:0 10px 24px -8px rgba(30,54,96,.55);
}
html, body, .stApp, button, input, textarea, select { font-family:'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif !important; }
.stApp { background: radial-gradient(900px 420px at 90% -8%, rgba(30,54,96,.08), transparent 62%), var(--bg); color: var(--ink); }
header[data-testid="stHeader"] { background: rgba(243,246,252,.82); backdrop-filter: blur(8px); }
#MainMenu, footer { visibility: hidden; }
.block-container { max-width: 1440px; padding-top: 3.6rem; padding-bottom: 4rem; }
[data-testid="stHorizontalBlock"] { gap: .85rem; align-items: stretch; }
h1, h2, h3, h4 { color: var(--ink); letter-spacing: -.025em; }
h2 { font-weight: 800 !important; font-size: 1.25rem !important; }
h3 { font-weight: 700 !important; font-size: 1rem !important; }
[data-testid="stCaptionContainer"], .stCaption { color: var(--muted); }
a { color: var(--blue); }

/* Encabezado de página */
.sv-head { display:flex; align-items:center; gap:16px; margin:0 0 1.2rem 0; padding:18px 22px; background:var(--surface); border:1px solid var(--line);
  border-radius:var(--r-lg); box-shadow:var(--sh-sm); position:relative; overflow:hidden; }
.sv-head::before { content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:linear-gradient(180deg,var(--blue),var(--blue-m)); }
.sv-head .ico { width:52px; height:52px; border-radius:16px; display:grid; place-items:center; font-size:1.5rem; flex:none; background:var(--soft); }
.sv-head .kick { font-size:.6875rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:var(--blue); margin:0; }
.sv-head h1 { font-size:1.5rem !important; font-weight:900 !important; margin:0 !important; padding:0 !important; line-height:1.1; letter-spacing:-.03em; color:var(--ink); }
.sv-head .sub { color:var(--muted); font-size:.875rem; margin:.15rem 0 0 0; }

/* Banner */
.sv-hero { position:relative; overflow:hidden; border-radius:var(--r-xl); padding:32px 36px; margin-bottom:1.2rem; color:#fff;
  background:radial-gradient(900px 340px at 95% -30%, rgba(255,255,255,.22), transparent 60%), linear-gradient(120deg,#18202A 0%,#142846 55%,#3A5D99 100%);
  box-shadow:0 22px 44px -18px rgba(24,32,42,.65); }
.sv-hero .mark { position:absolute; right:-26px; bottom:-54px; width:270px; opacity:.13; }
.sv-hero .eyebrow { display:inline-block; font-size:.6875rem; font-weight:800; letter-spacing:.15em; text-transform:uppercase; color:#DCE7FF;
  border:1px solid rgba(255,255,255,.34); background:rgba(255,255,255,.10); border-radius:999px; padding:6px 14px; margin-bottom:14px; }
.sv-hero h2 { color:#fff !important; font-size:2rem !important; font-weight:900 !important; margin:0 0 6px 0 !important; letter-spacing:-.03em; }
.sv-hero p { color:#D6E2FF; margin:0; font-size:1rem; max-width:680px; }
.sv-chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:16px; }
.sv-chip { font-size:.75rem; font-weight:600; padding:5px 12px; border-radius:999px; background:rgba(255,255,255,.14); color:#fff; border:1px solid rgba(255,255,255,.22); }

/* Indicadores (st.metric) */
[data-testid="stMetric"] { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:16px 18px 14px 20px;
  box-shadow:var(--sh-sm); position:relative; overflow:hidden; transition:transform .18s ease, box-shadow .18s ease, border-color .18s ease; }
[data-testid="stMetric"]:hover { transform:translateY(-2px); box-shadow:var(--sh); border-color:var(--line2); }
[data-testid="stMetric"]::before { content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:var(--blue); }
[data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"]::before { background:var(--violet); }
[data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"]::before { background:var(--teal); }
[data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"]::before { background:var(--gold); }
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * { color:var(--muted) !important; font-size:.75rem !important; font-weight:700; letter-spacing:.07em; text-transform:uppercase;
  white-space:normal !important; overflow:visible !important; text-overflow:clip !important; line-height:1.25; }
[data-testid="stMetricValue"] { font-size:1.5rem; font-weight:800; letter-spacing:-.03em; color:var(--ink); }
[data-testid="stMetricValue"] > div { white-space:normal; overflow:visible; text-overflow:clip; }

/* Tarjetas de planes del catálogo */
.sv-plan { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:18px 20px; box-shadow:var(--sh-sm); min-height:300px; margin-bottom:.6rem; }
.sv-plan .k { font-size:.6875rem; font-weight:800; letter-spacing:.12em; text-transform:uppercase; }
.sv-plan .t { font-size:1.15rem; font-weight:800; color:var(--ink); margin-top:4px; letter-spacing:-.02em; }
.sv-plan .m { color:var(--muted); font-size:.875rem; }
.sv-plan .p { font-size:1.05rem; font-weight:800; color:var(--blue); margin:10px 0 6px 0; }
.sv-plan ul { margin:0; padding-left:1.1rem; color:#2A3B5E; font-size:.85rem; }
.sv-plan li { margin:.15rem 0; }

/* Botones */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, a[data-testid="stLinkButton"] {
  border-radius:12px; font-weight:600; border:1px solid var(--line2); background:var(--surface); color:var(--ink); padding:.5rem 1.1rem; box-shadow:var(--sh-xs); transition:all .16s ease; }
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover { border-color:var(--blue); color:var(--blue); background:var(--soft); transform:translateY(-1px); }
.stButton > button[kind="primary"], .stFormSubmitButton > button, .stDownloadButton > button[kind="primary"] {
  background:linear-gradient(120deg,#142846 0%,#1E3660 55%,#3A5D99 100%); color:#fff; border:none; box-shadow:var(--sh-blue); }
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover { filter:brightness(1.08); color:#fff; box-shadow:0 14px 28px -10px rgba(30,54,96,.7); }
.stButton > button:active { transform:translateY(0) scale(.98); }
.stButton > button p, .stDownloadButton > button p { white-space:normal; line-height:1.2; }
.stButton > button { min-height:2.5rem; }
.stButton > button:disabled { opacity:.55; box-shadow:none; transform:none; }

/* Campos */
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="textarea"], .stTextArea textarea, .stNumberInput input, .stDateInput input, .stTimeInput input { border-radius:12px !important; }
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"]:focus-within > div { box-shadow:0 0 0 3px var(--ring) !important; border-color:var(--blue) !important; }
label, [data-testid="stWidgetLabel"] p { font-weight:600; color:#2A3B5E; font-size:.875rem; }
[data-testid="stPills"] button, [data-testid="stSegmentedControl"] button { border-radius:999px !important; font-weight:600; }

/* Pestañas */
[data-baseweb="tab-list"] { gap:4px; border-bottom:1px solid var(--line); }
button[data-baseweb="tab"] { font-weight:600; border-radius:12px 12px 0 0; padding:10px 16px; color:var(--muted); }
button[data-baseweb="tab"][aria-selected="true"] { color:var(--blue); }
[data-baseweb="tab-highlight"] { background-color:var(--blue) !important; height:3px !important; border-radius:6px; }

/* Contenedores, alertas, diálogos */
[data-testid="stVerticalBlockBorderWrapper"] { border-radius:var(--r-lg); border-color:var(--line) !important; background:var(--surface); box-shadow:var(--sh-xs); }
[data-testid="stExpander"] { border:1px solid var(--line); border-radius:var(--r); background:var(--surface); }
[data-testid="stAlert"] { border-radius:var(--r); }
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { border-radius:var(--r); overflow:hidden; border:1px solid var(--line); box-shadow:var(--sh-sm); }
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p { font-size:.8125rem; font-weight:600; color:var(--muted); margin:0 0 6px 0; }
[data-testid="stProgressBarTrack"] { height:10px !important; border-radius:999px !important; background:#E3E9F5 !important; overflow:hidden; }
[data-testid="stProgressBarTrack"] > div { border-radius:999px !important; background:linear-gradient(90deg,#1E3660,#3A5D99) !important; }
[data-testid="stProgress"] { margin-bottom:.5rem; }
div[role="dialog"] { border-radius:20px !important; border:1px solid var(--line); box-shadow:0 30px 70px -20px rgba(24,32,42,.55); }
hr { border-color:var(--line); }

/* Barra lateral (azul marino) */
[data-testid="stSidebar"] { background:linear-gradient(190deg,#121821 0%,#1E3660 100%); border-right:none; }
[data-testid="stSidebar"] * { color:#E3EBFB; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color:#A9BBE0; }
[data-testid="stSidebar"] .stButton > button { background:rgba(255,255,255,.07); border:1px solid rgba(255,255,255,.14); color:#F1F5FF; box-shadow:none; width:100%; }
[data-testid="stSidebar"] .stButton > button:hover { background:rgba(255,255,255,.16); border-color:rgba(255,255,255,.4); color:#fff; transform:none; }
[data-testid="stSidebar"] input { background:rgba(255,255,255,.09) !important; color:#fff !important; border:1px solid rgba(255,255,255,.16) !important; }
[data-testid="stSidebar"] input::placeholder { color:#9DB1DD !important; }
[data-testid="stSidebar"] [data-baseweb="select"] > div { background:rgba(255,255,255,.09) !important; border-color:rgba(255,255,255,.16) !important; }
[data-testid="stSidebar"] [data-baseweb="select"] input { color:#EAF0FC !important; background:transparent !important; border:none !important; }
.sv-side-logo { padding:6px 4px 14px 4px; }
.sv-side-logo img { width:190px; }
.sv-user { display:flex; align-items:center; gap:12px; padding:12px; border-radius:12px; background:rgba(255,255,255,.08); border:1px solid rgba(255,255,255,.12); margin:4px 0 14px 0; }
.sv-avatar { width:40px; height:40px; border-radius:12px; display:grid; place-items:center; font-weight:800; color:#fff; flex:none; background:linear-gradient(135deg,#3A5D99,#7C3AED); }
.sv-user .n { color:#fff !important; font-weight:700; font-size:.875rem; line-height:1.2; }
.sv-user .r { color:#B7C7EA !important; font-size:.75rem; font-weight:600; letter-spacing:.04em; }
[data-testid="stSidebar"] [role="radiogroup"] { gap:2px; }
[data-testid="stSidebar"] [role="radiogroup"] label { padding:9px 12px; border-radius:12px; width:100%; cursor:pointer; transition:background .15s ease; margin:0; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background:rgba(255,255,255,.09); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child,
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child > div:first-child { display:none !important; }
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight:600; font-size:.875rem; color:#DCE6FA; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked), [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {
  background:rgba(255,255,255,.17); box-shadow:inset 4px 0 0 var(--gold); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p, [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color:#fff !important; }

/* Tablero y tarjetas de trabajo */
.kb-wrap { background:var(--surface2); border:1px solid var(--line); border-radius:16px; padding:10px 10px 14px; min-height:100%; }
.kb-col { display:flex; align-items:center; justify-content:space-between; padding:10px 12px; border-radius:12px; background:var(--surface); border:1px solid var(--line); margin-bottom:10px; font-weight:800; font-size:.8125rem; box-shadow:var(--sh-xs); }
.kb-col .count { font-size:.75rem; font-weight:800; padding:2px 8px; border-radius:999px; color:#fff; min-width:1.6rem; text-align:center; }
.kb-pill { display:inline-block; font-size:.6875rem; font-weight:800; letter-spacing:.06em; text-transform:uppercase; padding:3px 8px; border-radius:999px; }
.kb-title { font-weight:700; font-size:.875rem; line-height:1.35; margin:6px 0 4px 0; color:var(--ink); display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }
.kb-meta { color:var(--muted); font-size:.75rem; line-height:1.35; }
.kb-meta.late { color:#DC2626; font-weight:700; }
.sv-card { background:var(--surface); border:1px solid var(--line); border-radius:var(--r); padding:14px 16px; margin-bottom:10px; box-shadow:var(--sh-xs); transition:box-shadow .16s ease, transform .16s ease; }
.sv-card:hover { box-shadow:var(--sh-sm); transform:translateY(-1px); }
.sv-card .t { font-weight:800; font-size:1rem; letter-spacing:-.01em; color:var(--ink); }
.sv-card .m { color:var(--muted); font-size:.8125rem; margin-top:2px; }
.sv-card .v { font-weight:800; color:var(--blue); margin-top:6px; }

/* Alertas inteligentes */
.sv-alert { display:flex; gap:12px; align-items:flex-start; padding:12px 14px; border-radius:var(--r); border:1px solid var(--line); background:var(--surface); margin-bottom:8px; box-shadow:var(--sh-xs); }
.sv-alert .dot { width:10px; height:10px; border-radius:50%; margin-top:6px; flex:none; }
.sv-alert .tx { font-size:.875rem; color:var(--ink); font-weight:500; }
.sv-alert .sub { color:var(--muted); font-size:.75rem; }
.sv-step { display:flex; gap:8px; margin:0 0 14px 0; }
.sv-step span { flex:1; height:6px; border-radius:999px; background:#DCE4F3; }
.sv-step span.on { background:linear-gradient(90deg,#1E3660,#3A5D99); }

.sv-badge, .sv-pill { display:inline-flex; align-items:center; gap:6px; font-size:.75rem; font-weight:700; padding:3px 11px; border-radius:999px; white-space:nowrap; border:1px solid transparent; }
.sv-goal-strip { display:flex; flex-wrap:wrap; gap:8px; margin:2px 0 12px; }
.sv-section { display:flex; align-items:center; gap:14px; margin:1.5rem 0 .7rem 0; }
.sv-section h3 { margin:0 !important; font-size:1rem !important; font-weight:800 !important; white-space:nowrap; }
.sv-section .rule { flex:1; height:1px; background:linear-gradient(90deg,var(--line2),transparent); }
.sv-section span.note { color:var(--muted); font-size:.8125rem; white-space:nowrap; }
.sv-foot { text-align:center; color:var(--faint); font-size:.8rem; margin-top:3rem; line-height:1.6; }
.sv-foot b { color:var(--ink, #0F172A); }
.sv-foot .lema { display:block; font-size:.9rem; font-weight:600; }
.sv-foot a { text-decoration:none !important; font-weight:600; }
.sv-foot .btns { display:flex; gap:8px; justify-content:center; flex-wrap:wrap; margin-top:8px; }
.sv-foot .btns a { color:#fff !important; padding:6px 14px; border-radius:999px; font-size:.78rem; }
.sv-foot .btns a.wa { background:#1FA855; }
.sv-foot .btns a.ig { background:linear-gradient(135deg,#F58529,#DD2A7B 50%,#8134AF); }
.sv-empty { text-align:center; padding:34px 18px; border:1.5px dashed var(--line2); border-radius:var(--r-lg); background:var(--surface2); color:var(--muted); }
.sv-empty .big { font-size:2rem; }
.sv-empty b { display:block; color:var(--ink); margin:6px 0 2px 0; }

/* Tabla de trabajo (columnas fijas, títulos completos, sin recortes tipo «Ho») */
.sv-stats { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; margin:0 0 1rem 0; }
.sv-stat { background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:12px 14px; box-shadow:var(--sh-xs); min-height:74px; display:flex; flex-direction:column; justify-content:center; }
.sv-stat .k { font-size:.6875rem; font-weight:800; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); }
.sv-stat .n { font-size:1.5rem; font-weight:800; letter-spacing:-.03em; color:var(--ink); line-height:1.15; margin-top:2px; }
.sv-stat.warn .n { color:#B45309; } .sv-stat.danger .n { color:#DC2626; } .sv-stat.ok .n { color:#16A34A; }
.sv-table-wrap { border:1px solid var(--line); border-radius:16px; background:var(--surface); box-shadow:var(--sh-sm); overflow:auto; max-height:min(70vh,720px); margin:.2rem 0 .8rem 0; }
table.sv-table { width:100%; table-layout:fixed; border-collapse:separate; border-spacing:0; font-size:.875rem; color:var(--ink); }
table.sv-table thead th { position:sticky; top:0; z-index:1; background:#F4F7FC; color:#64748B; font-size:.6875rem; font-weight:800; letter-spacing:.08em; text-transform:uppercase;
  text-align:left; padding:11px 14px; border-bottom:1px solid var(--line); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
table.sv-table tbody td { padding:12px 14px; border-bottom:1px solid var(--line); vertical-align:middle; height:56px; }
table.sv-table tbody tr:last-child td { border-bottom:none; }
table.sv-table tbody tr:hover td { background:#F5F8FF; }
table.sv-table tbody tr.is-late td { background:#FFF7F7; }
table.sv-table tbody tr.is-late td:first-child { box-shadow:inset 3px 0 0 #DC2626; }
table.sv-table tbody tr.is-done td { opacity:.72; }
table.sv-table .num, table.sv-table th.num { text-align:right; font-variant-numeric:tabular-nums; }
table.sv-table td.nw { white-space:nowrap; }
table.sv-table td .sv-pill { display:inline-block; max-width:100%; overflow:hidden; text-overflow:ellipsis; vertical-align:middle; }
table.sv-table .strong, .sv-title { font-weight:650; color:var(--ink); }
.sv-stack { display:flex; flex-direction:column; gap:2px; min-width:0; }
.sv-title { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; white-space:normal; line-height:1.35; word-break:break-word; }
.sv-stack .sub { color:var(--muted); font-size:.75rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
table.sv-table .muted { color:var(--muted); }
table.sv-table .money { font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
.sv-due { font-variant-numeric:tabular-nums; font-weight:650; white-space:nowrap; }
.sv-due.due-late { color:#DC2626; } .sv-due.due-today { color:#C2410C; } .sv-due.due-ok { color:var(--ink); }
.sv-person { display:flex; align-items:center; gap:8px; min-width:0; }
.sv-person span:last-child { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.sv-person .av { width:28px; height:28px; border-radius:50%; display:grid; place-items:center; color:#fff; font-size:.6875rem; font-weight:800; flex:none; }
.sv-bar { display:flex; align-items:center; gap:8px; min-width:0; }
.sv-bar .track { flex:1; height:7px; border-radius:999px; background:#E3E9F5; overflow:hidden; }
.sv-bar .fill { height:100%; border-radius:999px; background:linear-gradient(90deg,#1E3660,#3A5D99); }
.sv-bar .pct { font-size:.75rem; font-weight:700; color:var(--muted); min-width:32px; flex:none; text-align:right; font-variant-numeric:tabular-nums; }
.sv-table-foot { color:var(--muted); font-size:.75rem; margin:-.4rem 0 .8rem 4px; }
@media (max-width:900px) { .sv-stats { grid-template-columns:repeat(2,minmax(0,1fr)); } }

/* Embudo */
.sv-funnel .row { display:grid; grid-template-columns:minmax(120px,190px) 1fr 140px; align-items:center; gap:12px; margin:7px 0; }
.sv-funnel .lbl { font-size:.8125rem; font-weight:600; color:var(--ink); }
.sv-funnel .track { height:26px; border-radius:12px; background:#E9EEF8; overflow:hidden; }
.sv-funnel .fill { height:100%; border-radius:12px; display:flex; align-items:center; padding-left:10px; color:#fff; font-weight:800; font-size:.75rem; min-width:30px; }
.sv-funnel .conv { font-size:.75rem; font-weight:700; color:var(--muted); min-width:64px; text-align:right; }

/* Línea de tiempo */
.sv-tl { position:relative; margin:.4rem 0 .6rem 8px; padding-left:22px; border-left:2px solid var(--line2); }
.sv-tl .it { position:relative; padding:0 0 14px 0; }
.sv-tl .it::before { content:""; position:absolute; left:-30px; top:3px; width:12px; height:12px; border-radius:50%; background:var(--blue); border:3px solid var(--bg); box-shadow:0 0 0 1px var(--line2); }
.sv-tl .when { font-size:.75rem; color:var(--faint); font-weight:600; }
.sv-tl .what { font-size:.875rem; color:var(--ink); font-weight:600; }
.sv-tl .who { font-size:.75rem; color:var(--muted); }

/* Calendario */
.sv-cal { border:1px solid var(--line); border-radius:var(--r-lg); background:var(--surface); box-shadow:var(--sh-sm); overflow:hidden; margin:.3rem 0 1rem 0; }
.sv-cal .head, .sv-cal .week { display:grid; grid-template-columns:repeat(7, minmax(0,1fr)); }
.sv-cal .head div { background:var(--surface2); color:var(--muted); font-size:.6875rem; font-weight:800; letter-spacing:.1em; text-transform:uppercase; text-align:center; padding:10px 4px; border-bottom:1px solid var(--line); }
.sv-cal .day { min-height:118px; padding:6px 6px 8px 6px; border-right:1px solid var(--line); border-bottom:1px solid var(--line); background:var(--surface); overflow:hidden; }
.sv-cal .week .day:last-child { border-right:none; }
.sv-cal .day.out { background:var(--surface2); }
.sv-cal .day.out .n { color:var(--faint); }
.sv-cal .day.sel { background:#F2F6FF; box-shadow:inset 0 0 0 2px var(--blue-m); }
.sv-cal .day .n { display:inline-grid; place-items:center; min-width:26px; height:26px; border-radius:50%; font-size:.8125rem; font-weight:700; color:var(--ink); margin-bottom:4px; }
.sv-cal .day.today .n { background:var(--blue); color:#fff; box-shadow:var(--sh-blue); }
.sv-cal .ev { display:block; font-size:.6875rem; font-weight:600; line-height:1.25; padding:3px 6px; margin:0 0 3px 0; border-radius:6px; border-left:3px solid; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.sv-cal .more { font-size:.6875rem; font-weight:700; color:var(--muted); padding-left:4px; }
.sv-cal.tall .day { min-height:260px; }
.sv-legend { display:flex; flex-wrap:wrap; gap:14px; margin:.2rem 0 .8rem 2px; }
.sv-legend span { display:inline-flex; align-items:center; gap:6px; font-size:.75rem; font-weight:600; color:var(--muted); }
.sv-legend i { width:11px; height:11px; border-radius:6px; display:inline-block; }
.sv-cal-title { font-size:1.5rem; font-weight:900; letter-spacing:-.03em; color:var(--ink); margin:.1rem 0; }
.sv-agenda-day { font-size:.75rem; font-weight:800; letter-spacing:.1em; text-transform:uppercase; color:var(--blue); margin:1.1rem 0 .4rem 2px; }
.sv-agenda-item { display:flex; gap:14px; align-items:flex-start; background:var(--surface); border:1px solid var(--line); border-left:5px solid var(--blue); border-radius:var(--r); padding:11px 14px; margin-bottom:8px; box-shadow:var(--sh-xs); }
.sv-agenda-item .time { min-width:74px; font-weight:800; font-size:.875rem; color:var(--ink); font-variant-numeric:tabular-nums; }
.sv-agenda-item .ttl { font-weight:700; font-size:.875rem; color:var(--ink); }
.sv-agenda-item .det { color:var(--muted); font-size:.8125rem; margin-top:2px; }

/* Pantalla de acceso */
.sv-login-hero { position:relative; overflow:hidden; border-radius:20px; padding:46px 42px; color:#fff; min-height:520px;
  background:radial-gradient(800px 480px at 100% 0%, rgba(255,255,255,.2), transparent 60%), linear-gradient(150deg,#121821 0%,#142846 62%,#3A5D99 120%);
  box-shadow:0 30px 64px -24px rgba(24,32,42,.7); }
.sv-login-hero img.logo { width:230px; margin-bottom:38px; }
.sv-login-hero h2 { color:#fff !important; font-size:2rem !important; font-weight:900 !important; letter-spacing:-.03em; line-height:1.06; margin:0 0 16px 0 !important; }
.sv-login-hero p { color:#D6E2FF; font-size:1rem; max-width:430px; }
.sv-login-hero ul { list-style:none; padding:0; margin:26px 0 0 0; }
.sv-login-hero li { margin:12px 0; color:#EAF0FF; font-weight:500; display:flex; gap:10px; align-items:center; }
.sv-login-hero li::before { content:"✓"; display:grid; place-items:center; width:22px; height:22px; border-radius:50%; background:var(--gold); color:#18202A; font-size:.75rem; font-weight:800; flex:none; }
.sv-login-hero img.mark { position:absolute; right:-60px; bottom:-70px; width:340px; opacity:.12; }
.sv-kicker { font-size:.75rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:var(--blue); margin:.4rem 0 .2rem 0; }

@media (max-width:900px) { .sv-cal .day { min-height:84px; } .sv-cal .ev { font-size:.6875rem; padding:2px 4px; } }
@media (max-width:800px) { .block-container { padding:1rem .8rem; } .sv-hero { padding:22px 20px; } .sv-hero h2 { font-size:1.5rem !important; } .sv-login-hero { padding:30px 24px; min-height:0; }
  .sv-funnel .row { grid-template-columns:1fr; gap:4px; } }
@media (prefers-reduced-motion:reduce) { * { transition:none !important; } }
/* ---- Retícula, íconos y tablas sin recortes ---- */
.msi { font-family:'Material Symbols Rounded'; font-weight:400; font-style:normal; font-size:1.25rem; line-height:1; letter-spacing:normal; text-transform:none;
  white-space:nowrap; direction:ltr; font-feature-settings:'liga'; -webkit-font-smoothing:antialiased; display:inline-block; vertical-align:middle; }
.sv-head { padding:14px 20px; margin-bottom:1rem; }
.sv-head .ico { width:44px; height:44px; border-radius:12px; }
.sv-head .ico .msi { font-size:1.5rem; color:var(--blue); }
.sv-head h1 { font-size:1.5rem !important; }
.sv-empty .big .msi { font-size:2rem; color:var(--faint); }
.sv-hero { padding:20px 28px; margin-bottom:1rem; }
.sv-hero .eyebrow { margin-bottom:8px; padding:4px 12px; }
.sv-hero h2 { font-size:1.5rem !important; margin:0 0 2px 0 !important; }
.sv-hero p { font-size:.875rem; }
.sv-hero .sv-chips { margin-top:10px; }
.sv-hero .mark { width:190px; bottom:-40px; }
[data-testid="stColumn"]:has([data-testid="stMetric"]) :is([data-testid="stVerticalBlock"], [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stElementContainer"]:has([data-testid="stMetric"]), [data-testid="stMetric"]) { height:100%; }
[data-testid="stMetricValue"], .sv-stat .n, .sv-card .v, table.sv-table td { font-variant-numeric:tabular-nums; }
table.sv-table thead th { white-space:normal; overflow:visible; text-overflow:clip; line-height:1.3; vertical-align:bottom; word-break:normal; overflow-wrap:normal; }
table.sv-table td .sv-pill { max-width:none; overflow:visible; }
[data-testid="stButtonGroup"], [data-testid="stButtonGroup"] > div { flex-wrap:wrap; }
[data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [data-testid="stRadio"] > div, [data-testid="stSidebar"] [role="radiogroup"], [data-testid="stSidebar"] [role="radiogroup"] > div { width:100%; }
[data-testid="stSidebar"] [role="radiogroup"] label { display:flex !important; }
.kb-col { min-height:52px; }
.kb-col > span:first-child { line-height:1.2; padding-right:8px; }
.sv-cal-title { text-align:center; font-size:1.25rem; line-height:2.5rem; margin:0; }
.sv-legend { gap:6px 14px; }
button:focus-visible, a:focus-visible, [role="radio"]:focus-visible { outline:2px solid var(--blue) !important; outline-offset:2px; }
/* ---- Fuentes: Plus Jakarta Sans en títulos, Inter con cifras tabulares en el cuerpo ---- */
html, body, .stApp { font-feature-settings:'cv11','ss01','ss03'; -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility; }
h1, h2, h3, .sv-head h1, .sv-hero h2, .sv-section h3, .sv-cal-title, [data-testid="stMetricValue"], .sv-stat .n, .doc-card .t {
  font-family:'Plus Jakarta Sans', 'Inter', system-ui, sans-serif !important; letter-spacing:-.02em; }
/* ---- Barra de Streamlit Cloud (Share, estrella, editar, GitHub) oculta ----
   OJO: NO se oculta [data-testid="stToolbar"] completo: ahí vive el botón para volver a abrir el menú lateral
   (stExpandSidebarButton). Si se oculta, al cerrar el menú no hay forma de volver a navegar. */
[data-testid="stToolbarActions"], [data-testid="stAppDeployButton"], .stAppDeployButton, [data-testid="stDecoration"],
[data-testid="stMainMenu"], [data-testid="stStatusWidget"] { display:none !important; }
[data-testid="stToolbar"] { background:transparent !important; }
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapseButton"] { display:flex !important; visibility:visible !important; opacity:1 !important; }
[data-testid="stExpandSidebarButton"] button, button[data-testid="stExpandSidebarButton"] {
  background:var(--blue) !important; color:#fff !important; border-radius:12px !important; box-shadow:var(--sh-blue); }
[data-testid="stExpandSidebarButton"] svg, [data-testid="stExpandSidebarButton"] span { color:#fff !important; fill:#fff !important; }
[data-testid="stSidebarCollapseButton"] button { color:#fff !important; }
header[data-testid="stHeader"] { background:transparent; backdrop-filter:none; }
/* ---- Tabla editable en el mismo lugar ---- */
[class*="st-key-itbl-"] { padding:0 !important; overflow:hidden; }
[class*="st-key-itbl-"] > div, [class*="st-key-itbl-"] > [data-testid="stVerticalBlock"] { gap:0 !important; }
.it-head { display:grid; gap:.5rem; padding:10px 14px; background:#F4F7FC; border-bottom:1px solid var(--line); }
.it-head span { font-size:.6875rem; font-weight:800; letter-spacing:.08em; text-transform:uppercase; color:#64748B; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.it-head span.num { text-align:right; }
[class*="st-key-itbl-"] [data-testid="stHorizontalBlock"] { gap:.5rem; padding:4px 14px; border-bottom:1px solid var(--line); min-height:46px; transition:background .12s ease; }
[class*="st-key-itbl-"] [data-testid="stHorizontalBlock"]:hover { background:#F7FAFF; }
[class*="st-key-itbl-"] [data-testid="stElementContainer"] { margin:0 !important; }
.it-cell { font-size:.875rem; color:var(--ink); min-width:0; overflow:hidden; }
.it-cell .sv-person span:last-child { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
[class*="st-key-itbl-"] :is([data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stDateInputField"], [data-baseweb="input"], [data-baseweb="select"] > div, [data-testid="stSelectbox"] div:has(> input)) {
  background:transparent !important; border-color:transparent !important; box-shadow:none !important; min-height:36px; }
[class*="st-key-itbl-"] :is([data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-baseweb="input"], [data-baseweb="select"] > div, [data-testid="stSelectbox"] div:has(> input)):hover {
  border-color:var(--line2) !important; background:#fff !important; }
[class*="st-key-itbl-"] :is([data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-baseweb="input"], [data-baseweb="select"] > div, [data-testid="stSelectbox"] div:has(> input)):focus-within {
  border-color:var(--blue) !important; background:#fff !important; box-shadow:0 0 0 3px var(--ring) !important; }
[class*="st-key-itbl-"] [data-testid="stMarkdownContainer"] { margin-bottom:0 !important; }
[class*="st-key-itbl-"] input { font-size:.875rem !important; font-weight:600; color:var(--ink); }
[class*="st-key-itbl-"] [data-testid="stNumberInputStepUp"], [class*="st-key-itbl-"] [data-testid="stNumberInputStepDown"] { display:none; }
/* ---- Documentos en tarjetas y editor con hoja ---- */
.doc-card { display:flex; gap:12px; align-items:flex-start; }
.doc-card .ic { width:42px; height:42px; border-radius:12px; display:grid; place-items:center; flex:none; }
.doc-card .ic.w { background:#E7ECF5; color:#1E3660; } .doc-card .ic.x { background:#E3F6EA; color:#15803D; }
.doc-card .t { font-weight:700; font-size:.9375rem; line-height:1.3; color:var(--ink); display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.doc-card .m { color:var(--muted); font-size:.75rem; margin-top:3px; }
.doc-page { background:#fff; border:1px solid var(--line); border-radius:12px; box-shadow:var(--sh); padding:40px 48px; max-height:70vh; overflow:auto;
  font-family:'Inter', serif; font-size:.875rem; line-height:1.6; color:#1F2A44; }
.doc-page h1 { font-size:1.25rem !important; margin:.2rem 0 .6rem 0 !important; } .doc-page h2 { font-size:1rem !important; margin:.8rem 0 .4rem 0 !important; }
.doc-page h3 { font-size:.9375rem !important; margin:.6rem 0 .3rem 0 !important; } .doc-page p { margin:0 0 .55rem 0; } .doc-page li { margin-left:1.1rem; }
[class*="st-key-docedit"] textarea { font-family:'Inter', system-ui, sans-serif !important; font-size:.875rem !important; line-height:1.6 !important; }
/* ---- Encabezado de página: título a la izquierda, acciones principales a la derecha ---- */
.st-key-pagehead { background:var(--surface); border:1px solid var(--line); border-radius:16px; box-shadow:var(--sh-sm); padding:12px 20px;
  margin-bottom:.9rem; position:relative; overflow:hidden; }
.st-key-pagehead [data-testid="stMarkdownContainer"] { margin-bottom:0 !important; }
.st-key-pagehead { padding:16px 20px; }
.st-key-pagehead::before { content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:linear-gradient(180deg,var(--blue),var(--blue-m)); }
.sv-head.flat { background:none; border:none; box-shadow:none; padding:0; margin:0; }
.sv-head.flat::before { display:none; }
.st-key-pageactions [data-testid="stHorizontalBlock"] { justify-content:flex-end; }
.st-key-pageactions .stButton > button { white-space:nowrap; }
/* ---- Menú lateral agrupado ---- */
[class*="st-key-nav-"] [role="radiogroup"] > :first-child, [class*="st-key-nav-"] [role="radiogroup"] > :nth-child(6) { margin-top:26px !important; position:relative; overflow:visible; }
[class*="st-key-nav-"] [role="radiogroup"] > :first-child::before, [class*="st-key-nav-"] [role="radiogroup"] > :nth-child(6)::before {
  position:absolute; top:-20px; left:12px; font-size:.6875rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; color:#8FA3D1; pointer-events:none; }
[class*="st-key-nav-"] [role="radiogroup"] > :first-child::before { content:"Trabajo"; }
.st-key-nav-leader [role="radiogroup"] > :nth-child(6)::before { content:"Dirección"; }
.st-key-nav-employee [role="radiogroup"] > :nth-child(6)::before { content:"Personal"; }
/* ---- Inicio compacto y selector de vista con aspecto de pestañas ---- */
.sv-hero { padding:18px 26px; } .sv-hero .eyebrow { display:none; } .sv-hero .sv-chips { margin-top:8px; }
[data-testid="stSegmentedControl"] button { padding:6px 14px !important; font-size:.875rem !important; }
[data-testid="stSegmentedControl"] { margin-bottom:.4rem; }
[class*="st-key-nav-"] { margin-top:.2rem; }
.st-key-sidefoot .stButton > button { font-size:.8125rem; padding:.4rem .6rem; }
/* ---- Acciones de las tarjetas del tablero comercial ---- */
[class*="st-key-sact-"] [data-testid="stHorizontalBlock"] { gap:.35rem; }
[class*="st-key-sact-"] button { font-size:.8125rem !important; padding:.4rem .5rem !important; min-height:2.25rem; }
[class*="st-key-sact-"] button p { white-space:nowrap !important; overflow:hidden; text-overflow:ellipsis; }
/* ---- Simetría: todo centrado sobre un mismo eje ---- */
.block-container { margin-inline:auto; }
.sv-head-side { display:flex; align-items:center; gap:12px; }
.sv-head-side .ico { width:44px; height:44px; border-radius:12px; display:grid; place-items:center; background:var(--soft); flex:none; }
.sv-head-side .ico .msi { font-size:1.5rem; color:var(--blue); }
.sv-head-side .kick { margin:0; font-size:.75rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; color:var(--blue); }
.sv-head-mid { text-align:center; }
.sv-head-mid h1 { margin:0 !important; padding:0 !important; font-size:1.5rem !important; font-weight:900 !important; letter-spacing:-.03em; line-height:1.15; }
.sv-head-mid .sub { margin:.2rem 0 0 0; color:var(--muted); font-size:.875rem; }
.st-key-pageactions .stButton { display:flex; justify-content:flex-end; }
.st-key-pageactions .stButton > button { width:auto !important; min-width:9rem; padding:.5rem .9rem; font-size:.875rem; }
.st-key-pageactions .stButton > button p { white-space:nowrap !important; }
.st-key-pageactions [data-testid="stHorizontalBlock"] { gap:.5rem; flex-wrap:nowrap; }
.st-key-pageactions [data-testid="stColumn"] { width:auto !important; flex:0 0 auto !important; min-width:0; }
.sv-section { display:grid; grid-template-columns:1fr auto 1fr; align-items:center; gap:16px; }
.sv-section .mid { text-align:center; }
.sv-section .mid h3 { white-space:normal; }
.sv-section .mid .note { display:block; margin-top:2px; }
.sv-section .rule.l { background:linear-gradient(90deg, transparent, var(--line2)); }
.sv-section .rule.r { background:linear-gradient(90deg, var(--line2), transparent); }
.sv-hero { text-align:center; }
.sv-hero p { margin-inline:auto; }
.sv-hero .sv-chips { justify-content:center; }
[data-testid="stMetric"] { display:flex; flex-direction:column; align-items:center; text-align:center; }
[data-testid="stMetric"]::before { left:0; right:0; top:0; bottom:auto; width:auto; height:4px; }
[data-testid="stMetric"] > div, [data-testid="stMetricLabel"], [data-testid="stMetricValue"], [data-testid="stMetricDelta"] { width:100%; justify-content:center; text-align:center; }
[data-testid="stMetricLabel"] p, [data-testid="stMetricLabel"] div { justify-content:center; text-align:center; }
.sv-stat { align-items:center; text-align:center; }
.kb-col { justify-content:center; gap:10px; }
.sv-card { text-align:center; }
table.sv-table th, table.sv-table td, table.sv-table .num, table.sv-table th.num { text-align:center; }
table.sv-table th:first-child, table.sv-table td:first-child { text-align:left; }
table.sv-table .sv-person { justify-content:center; }
table.sv-table td:first-child .sv-person { justify-content:flex-start; }
.it-head span, .it-head span.num { text-align:center; }
.it-head span:first-child { text-align:left; }
[class*="st-key-itbl-"] [data-testid="stColumn"]:not(:first-of-type) .it-cell { text-align:center; }
[class*="st-key-itbl-"] [data-testid="stColumn"]:not(:first-of-type) .sv-person { justify-content:center; }
[class*="st-key-itbl-"] [data-testid="stColumn"]:not(:first-of-type) input { text-align:center; }
[class*="st-key-itbl-"] [data-testid="stColumn"]:not(:first-of-type) [data-baseweb="select"] > div > div:first-child { justify-content:center; }
[class*="st-key-itbl-"] [data-testid="stColumn"]:not(:first-of-type) .stPopover { display:flex; justify-content:center; }
[data-testid="stElementContainer"]:has(> [data-testid="stButtonGroup"]) { align-self:center; }
[data-testid="stPopoverBody"] [data-testid="stElementContainer"]:has(> [data-testid="stButtonGroup"]) { align-self:stretch; }
.sv-side-logo { text-align:center; }
.sv-user { flex-direction:column; text-align:center; gap:6px; }
.sv-cal-title { text-align:center; }
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


def initials(name):
    parts = [p for p in (name or "").split() if p]
    return ("".join(p[0] for p in parts[:2]) or "S").upper()


def avatar_color(name):
    return AVATAR_COLORS[sum(ord(c) for c in (name or "?")) % len(AVATAR_COLORS)]


def tone_style(tone):
    fg, bg, border, _ = TONES.get(tone, TONES["neutral"])
    return f"color:{fg};background:{bg};border-color:{border}"


def pill_html(text_, tone="neutral", icon="", title=""):
    prefix = f"{escape(icon)} " if icon else ""
    tip = f' title="{escape(title)}"' if title else ""
    return f'<span class="sv-pill"{tip} style="{tone_style(tone)}">{prefix}{escape(str(text_))}</span>'


def avatar_html(name, size=28):
    return (f'<span class="av" style="background:{avatar_color(name)};width:{size}px;height:{size}px">{escape(initials(name))}</span>')


def person_html(name):
    if not name:
        return '<span class="muted">—</span>'
    return f'<span class="sv-person" title="{escape(name)}">{avatar_html(name)}<span>{escape(name)}</span></span>'


def bar_html(percent, tone="info"):
    value = max(0.0, min(100.0, float(percent or 0)))
    color = TONES.get(tone, TONES["info"])[3]
    fill = f"background:{color}" if tone != "info" else ""
    return (f'<div class="sv-bar"><div class="track"><div class="fill" style="width:{value:.0f}%;{fill}"></div></div>'
            f'<span class="pct">{value:.0f}%</span></div>')


def funnel_html(rows):
    """rows: [(etiqueta, cantidad, porcentaje_conversion|None, color)]. El ancho es proporcional a la primera etapa."""
    top = max([r[1] for r in rows] + [1])
    out = []
    for label, count, conv, color in rows:
        width = max(4.0, 100.0 * count / top) if count else 0
        conv_text = f"{conv}% de la anterior" if conv is not None else ""
        out.append(f'<div class="row"><div class="lbl">{escape(label)}</div><div class="track"><div class="fill" style="width:{width:.0f}%;background:{color}">'
                   f'{count if count else ""}</div></div><div class="conv">{escape(conv_text)}</div></div>')
    return f'<div class="sv-funnel">{"".join(out)}</div>'


def timeline_html(items):
    """items: [(cuando, qué, quién)]."""
    rows = "".join(f'<div class="it"><div class="when">{escape(w)}</div><div class="what">{escape(t)}</div>'
                   + (f'<div class="who">{escape(who)}</div>' if who else "") + "</div>" for w, t, who in items)
    return f'<div class="sv-tl">{rows}</div>'


def page_side_html(icon, kicker):
    """Zona izquierda del encabezado: ícono y etiqueta de la sección (la derecha lleva las acciones)."""
    return f'<div class="sv-head-side"><div class="ico">{icon_html(icon)}</div><p class="kick">{escape(kicker)}</p></div>'


def page_title_html(icon, kicker, title, subtitle=""):  # noqa: ARG001
    """Zona central del encabezado: título y subtítulo centrados."""
    sub = f'<p class="sub">{escape(subtitle)}</p>' if subtitle else ""
    return f'<div class="sv-head-mid"><h1>{escape(title)}</h1>{sub}</div>'


def page_header(icon, kicker, title, subtitle=""):
    sub = f'<p class="sub">{escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f'<div class="sv-head"><div class="ico">{icon_html(icon)}</div><div><p class="kick">{escape(kicker)}</p>'
        f'<h1>{escape(title)}</h1>{sub}</div></div>', unsafe_allow_html=True)


def hero(eyebrow, title, subtitle, chips=()):
    mark = data_uri(MARK_WHITE_PATH)
    chip_html = "".join(f'<span class="sv-chip">{escape(c)}</span>' for c in chips)
    st.markdown(
        f'<div class="sv-hero"><img class="mark" src="{mark}" alt=""><span class="eyebrow">{escape(eyebrow)}</span>'
        f'<h2 title="{escape(subtitle)}">{escape(title)}</h2><div class="sv-chips">{chip_html}</div></div>', unsafe_allow_html=True)


def plan_card_html(name, tagline, for_whom, includes, price_text, tone="info"):
    """Tarjeta de un plan del catálogo (HTML escapado)."""
    color = TONES.get(tone, TONES["info"])[3]
    items = "".join(f"<li>{escape(item)}</li>" for item in includes)
    return (f'<div class="sv-plan" style="border-top:5px solid {color}"><div class="k" style="color:{color}">{escape(for_whom)}</div>'
            f'<div class="t">{escape(name)}</div><div class="m">{escape(tagline)}</div><div class="p">{escape(price_text)}</div>'
            f'<ul>{items}</ul></div>')


def badge(text_, color="#1E3660"):
    return f'<span class="sv-badge" style="background:{color}1f;color:{color};border-color:{color}44">{escape(text_)}</span>'


def section(title, note=""):
    """Título de sección centrado entre dos líneas simétricas; la nota va debajo, también centrada."""
    sub = f'<span class="note">{escape(note)}</span>' if note else ""
    st.markdown(f'<div class="sv-section"><div class="rule l"></div><div class="mid"><h3>{escape(title)}</h3>{sub}</div><div class="rule r"></div></div>',
                unsafe_allow_html=True)


def empty_state(title, text_="", icon="📭"):
    st.markdown(f'<div class="sv-empty"><div class="big">{icon_html(icon)}</div><b>{escape(title)}</b>{escape(text_)}</div>', unsafe_allow_html=True)


def sidebar_brand(name, role_label):
    logo = data_uri(LOGO_WHITE_PATH)
    st.markdown(
        f'<div class="sv-side-logo"><img src="{logo}" alt="SAVA SOFTWARE"></div>'
        f'<div class="sv-user"><div class="sv-avatar">{escape(initials(name))}</div>'
        f'<div><div class="n">{escape(name)}</div><div class="r">{escape(role_label)}</div></div></div>', unsafe_allow_html=True)


def stat_strip(items):
    """items: [(etiqueta, valor, tono|'')]. Cuatro cajas simétricas encima de un tablero."""
    cells = []
    for label, value, tone in items:
        cells.append(f'<div class="sv-stat {escape(tone or "")}"><div class="k">{escape(str(label))}</div>'
                     f'<div class="n">{escape(str(value))}</div></div>')
    st.markdown(f'<div class="sv-stats">{"".join(cells)}</div>', unsafe_allow_html=True)


def kanban_header(state, count):
    color = STATE_COLORS.get(state, "#64748B")
    st.markdown(
        f'<div class="kb-col" style="border-top:4px solid {color}"><span>{escape(state)}</span>'
        f'<span class="count" style="background:{color}">{count}</span></div>', unsafe_allow_html=True)


def task_card_head(title, priority, meta=""):
    color = PRIORITY_COLORS.get(priority, "#64748B")
    st.markdown(
        f'<span class="kb-pill" style="background:{color}1f;color:{color}">{escape(priority)}</span>'
        f'<div class="kb-title">{escape(title)}</div><div class="kb-meta">{escape(meta)}</div>', unsafe_allow_html=True)


def info_card(title, meta="", value="", accent="#1E3660"):
    st.markdown(
        f'<div class="sv-card" style="border-top:4px solid {accent}"><div class="t">{escape(title)}</div>'
        f'<div class="m">{escape(meta)}</div>' + (f'<div class="v">{escape(value)}</div>' if value else "") + "</div>", unsafe_allow_html=True)


def alert_html(level, text_, sub=""):
    color = ALERT_COLORS.get(level, "#1E3660")
    extra = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    return (f'<div class="sv-alert"><span class="dot" style="background:{color};box-shadow:0 0 0 4px {color}22"></span>'
            f'<div><div class="tx">{escape(text_)}</div>{extra}</div></div>')


def alert_card(level, text_, sub=""):
    st.markdown(alert_html(level, text_, sub), unsafe_allow_html=True)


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
    st.markdown(footer_html(), unsafe_allow_html=True)


def footer_html():
    """Pie de SAVA: nombre, lema, enlace y botones directos a WhatsApp e Instagram."""
    return (
        f'<div class="sv-foot"><b>SAVA SOFTWARE</b> · Buga, Valle del Cauca<span class="lema">{escape(LEMA)}</span>'
        f'<a href="{WEB}" target="_blank" rel="noopener noreferrer">savasoftware.streamlit.app</a>'
        f'<div class="btns"><a class="wa" href="https://wa.me/{WHATSAPP}" target="_blank" rel="noopener noreferrer">WhatsApp</a>'
        f'<a class="ig" href="{INSTAGRAM}" target="_blank" rel="noopener noreferrer">Instagram</a></div></div>'
    )
