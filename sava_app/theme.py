"""Sistema de diseño de SAVA SOFTWARE: fondo blanco, azul SAVA y tarjetas limpias.

Colores tomados de la página web (``sava-web/assets/style.css``): un solo azul ``#1D4ED8``, verde ``#22C55E`` de acento, tinta ``#0F172A``,
grafito ``#1E232B`` / ``#0D1117`` y fondo ``#F6F8FB``.

Tokens, tarjetas con borde redondeado, pastillas de estado, títulos de sección y accesos rápidos con la marca
de SAVA. Todo color sale de un token. Solo HTML/CSS: sin JavaScript.
Las funciones ``*_html`` son puras (devuelven texto escapado) y se prueban sin Streamlit.
"""
import re
from html import escape

import streamlit as st

from sava_app.branding import BRAND_NAME, CARD_LOGO_PATH, INSTAGRAM, LEMA, LOGO_WHITE_PATH, WEB, WHATSAPP, data_uri

BRAND = {"blue": "#1D4ED8", "blue_dark": "#1E40AF", "soft": "#F1F4F9", "ink": "#0F172A", "dark": "#0D1117"}

# tono -> (texto, fondo, borde, sólido)
TONES = {
    "info": ("#1D4ED8", "#E9EDF5", "#C5CEDD", "#1D4ED8"),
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
AVATAR_COLORS = ("#1D4ED8", "#7C3AED", "#0D9488", "#EA580C", "#DB2777", "#0891B2", "#65A30D", "#B45309")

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
  --bg:#F6F8FB; --surface:#FFFFFF; --surface2:#F8FAFC; --hover:#F1F4F9; --line:#E2E8F0; --line2:#CBD5E1;
  --ink:#0F172A; --muted:#475569; --faint:#64748B;
  --blue:#1D4ED8; --blue-d:#1E40AF; --green:#22C55E;
  --grafito:radial-gradient(520px 260px at 100% 0,rgba(29,78,216,.6),transparent 72%),linear-gradient(160deg,#0D1117,#1E232B); --soft:#F1F4F9; --ring:rgba(29,78,216,.2); --wa:#128C4B;
  --r:12px; --r-lg:16px; --r-xl:18px;
  --sh-xs:0 1px 2px rgba(15,23,42,.05); --sh-sm:0 1px 3px rgba(15,23,42,.06); --sh:0 10px 28px -14px rgba(15,23,42,.22); --sh-blue:0 6px 16px -8px rgba(29,78,216,.6);
}
html, body, .stApp, button, input, textarea, select { font-family:'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif !important; }
.stApp { background:var(--bg); color:var(--ink); }
header[data-testid="stHeader"] { background:transparent; }
[data-testid="stToolbarActions"], [data-testid="stToolbarActionButton"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"], [data-testid="stDecoration"] { display:none !important; }
#MainMenu, footer { visibility: hidden; }
.block-container { max-width: 1200px; padding-top: 1.1rem; padding-bottom: 4rem; }
[data-testid="stHorizontalBlock"] { gap: .85rem; align-items: stretch; }
h1, h2, h3, h4 { color: var(--ink); letter-spacing: -.025em; }
h2 { font-weight: 800 !important; font-size: 1.25rem !important; }
h3 { font-weight: 700 !important; font-size: 1rem !important; }
[data-testid="stCaptionContainer"], .stCaption { color: var(--muted); }
a { color: var(--blue); }

/* Encabezado de página */
.sv-head { display:flex; align-items:center; gap:16px; margin:0 0 1.2rem 0; padding:18px 22px; background:var(--surface); border:1px solid var(--line);
  border-radius:var(--r-lg); box-shadow:var(--sh-sm); position:relative; overflow:hidden; }
.sv-head::before { content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:linear-gradient(180deg,var(--green),var(--blue)); }
.sv-head .ico { width:52px; height:52px; border-radius:16px; display:grid; place-items:center; font-size:1.5rem; flex:none; background:var(--soft); }
.sv-head .kick { font-size:.6875rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:var(--blue); margin:0; }
.sv-head h1 { font-size:1.5rem !important; font-weight:900 !important; margin:0 !important; padding:0 !important; line-height:1.1; letter-spacing:-.03em; color:var(--ink); }
.sv-head .sub { color:var(--muted); font-size:.875rem; margin:.15rem 0 0 0; }

/* Saludo de Inicio */
.sv-hero { position:relative; overflow:hidden; text-align:center; background:var(--grafito); border:1px solid #2D3441; border-radius:var(--r-lg);
  box-shadow:var(--sh-sm); padding:20px 24px; margin-bottom:1rem; }
.sv-hero::before { content:""; position:absolute; left:0; right:0; top:0; height:4px; background:linear-gradient(90deg,var(--green),var(--blue)); }
.sv-hero h2 { color:#fff !important; font-size:1.7rem !important; font-weight:900 !important; margin:0 !important; padding:0 !important; letter-spacing:-.03em; }
.sv-chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; justify-content:center; }
.sv-chip { font-size:.8rem; font-weight:600; padding:4px 13px; border-radius:999px; background:var(--soft); color:var(--blue-d); }

/* Mensaje del día (arriba a la derecha) */
.sv-daily { display:flex; align-items:center; gap:9px; width:fit-content; max-width:min(560px, 100%); margin:0 0 1rem auto; padding:7px 16px 7px 11px;
  border-radius:999px; background:var(--surface); border:1px solid #CBD5E1; box-shadow:var(--sh-sm); font-size:.84rem; font-weight:600; color:var(--ink); line-height:1.25; }
.sv-daily .msi { color:var(--blue); font-size:1.15rem; flex:none; }

/* Indicadores (st.metric) */
[data-testid="stMetric"] { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:16px 18px 14px 20px;
  box-shadow:var(--sh-sm); position:relative; overflow:hidden; transition:transform .18s ease, box-shadow .18s ease, border-color .18s ease; }
[data-testid="stMetric"]:hover { transform:translateY(-2px); box-shadow:var(--sh); border-color:var(--line2); }
[data-testid="stMetric"]::before { content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:var(--blue); }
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
  background:var(--blue); color:#fff; border:1px solid var(--blue); box-shadow:var(--sh-blue); }
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover { background:var(--blue-d); border-color:var(--blue-d); color:#fff; }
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
[data-testid="stProgressBarTrack"] > div { border-radius:999px !important; background:var(--blue) !important; }
[data-testid="stProgress"] { margin-bottom:.5rem; }
div[role="dialog"] { border-radius:20px !important; border:1px solid var(--line); box-shadow:0 30px 70px -20px rgba(24,32,42,.55); }
hr { border-color:var(--line); }

/* Barra lateral (blanca, sección activa en azul) */
[data-testid="stSidebar"] { background:linear-gradient(180deg,#0D1117,#1E232B); border-right:none; }
[data-testid="stSidebar"] .stButton > button { width:100%; background:rgba(255,255,255,.06); border-color:rgba(148,163,184,.35); color:#fff; box-shadow:none; }
[data-testid="stSidebar"] .stButton > button:hover { background:var(--blue); border-color:var(--blue); color:#fff; }
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { color:#E2E8F0; }
.sv-side-logo { padding:6px 4px 12px 4px; text-align:center; }
.sv-side-logo img { width:172px; }
.sv-user { display:flex; align-items:center; gap:11px; padding:10px 12px; border-radius:12px; background:rgba(255,255,255,.06); border:1px solid rgba(148,163,184,.25); margin:2px 0 12px 0; }
.sv-avatar { width:38px; height:38px; border-radius:50%; display:grid; place-items:center; font-weight:800; font-size:.85rem; color:#fff; flex:none; background:var(--blue); }
.sv-user .n { color:#fff; font-weight:700; font-size:.875rem; line-height:1.25; }
.sv-user .r { color:#CBD5E1; font-size:.75rem; font-weight:500; }
[data-testid="stSidebar"] [role="radiogroup"] { gap:3px; }
[data-testid="stSidebar"] [role="radiogroup"] label { padding:9px 12px; border-radius:10px; width:100%; cursor:pointer; transition:background .15s ease; margin:0; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background:rgba(255,255,255,.08); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child,
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child > div:first-child { display:none !important; }
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight:600; font-size:.92rem; color:#E2E8F0; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked), [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] { background:var(--blue); box-shadow:inset 4px 0 0 var(--green); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p, [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color:#fff !important; font-weight:700; }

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
.sv-step span.on { background:var(--blue); }

.sv-badge, .sv-pill { display:inline-flex; align-items:center; gap:6px; font-size:.75rem; font-weight:700; padding:3px 11px; border-radius:999px; white-space:nowrap; border:1px solid transparent; }
.sv-goal-strip { display:flex; flex-wrap:wrap; gap:8px; margin:2px 0 12px; }
.sv-section { display:flex; align-items:center; gap:14px; margin:1.5rem 0 .7rem 0; }
.sv-section h3 { margin:0 !important; font-size:1rem !important; font-weight:800 !important; white-space:nowrap; }
.sv-section .rule { flex:1; height:1px; background:linear-gradient(90deg,var(--line2),transparent); }
.sv-section span.note { color:var(--muted); font-size:.8125rem; white-space:nowrap; }
.sv-foot { position:relative; isolation:isolate; overflow:hidden; display:flex; align-items:center; justify-content:space-between; gap:1.6rem; max-width:900px; margin:3rem auto 0;
  padding:1.7rem 1.6rem 1.5rem; border-radius:22px; border:1px solid rgba(148,163,184,.28); background:var(--grafito); color:#fff; line-height:1.35; box-shadow:0 14px 34px rgba(13,17,23,.26); }
.sv-foot::before { content:""; position:absolute; left:0; right:0; top:0; height:5px; background:linear-gradient(90deg,var(--green) 0 45%,var(--blue) 100%); }
.sv-foot .id { display:flex; align-items:center; gap:1.1rem; min-width:0; }
.sv-foot .logo { flex:none; width:168px; height:auto; }
.sv-foot .txt { min-width:0; padding-left:1.1rem; border-left:1px solid rgba(255,255,255,.26); }
.sv-foot b { display:block; font-size:1.6rem; font-weight:800; line-height:1.1; color:#fff; }
.sv-foot .lema { display:block; margin-top:.3rem; font-size:.98rem; font-weight:600; color:#E2E8F0; }
.sv-foot .web { font-size:.86rem; color:#CBD5E1 !important; text-decoration:none !important; }
.sv-foot .btns { flex:none; display:grid; gap:.55rem; width:210px; }
.sv-foot .btns a { display:grid; place-content:center; text-align:center; min-height:52px; padding:.4rem .5rem; border-radius:14px; font-size:.92rem; font-weight:800; line-height:1.2; text-decoration:none !important; white-space:nowrap; }
.sv-foot .btns small { display:block; font-size:.72rem; font-weight:700; }
.sv-foot .btns a.wa { background:#25D366; color:#06301A !important; }
.sv-foot .btns a.ig { background:linear-gradient(120deg,#6D28D9,#BE185D 60%,#C2410C); color:#fff !important; }
@media (max-width:760px) { .sv-foot { flex-direction:column; align-items:stretch; max-width:420px; padding:1.5rem 1rem 1rem; gap:1rem; } .sv-foot .id { flex-direction:column; align-items:flex-start; } .sv-foot .txt { padding-left:0; border-left:0; }
  .sv-foot b { font-size:1.35rem; } .sv-foot .btns { width:100%; grid-template-columns:repeat(auto-fit,minmax(130px,1fr)); } }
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
table.sv-table tbody tr:hover td { background:#F6F8FB; }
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
.sv-bar .fill { height:100%; border-radius:999px; background:var(--blue); }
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
.sv-cal .day.sel { background:#F1F4F9; box-shadow:inset 0 0 0 2px var(--blue); }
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

/* Pantalla de acceso: dos bloques a toda la ventana, grafito con el logo en grande y azul pleno para entrar */
.stApp:has(.st-key-login-page) { background:#0D1117; }
.stApp:has(.st-key-login-page) [data-testid="stHeader"] { display:none; }
.block-container:has(.st-key-login-page) { max-width:none; padding:0; }
.block-container:has(.st-key-login-page) > [data-testid="stVerticalBlock"] { gap:0 !important; }
.st-key-login-page > [data-testid="stHorizontalBlock"], .st-key-login-page [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] { gap:0; min-height:100vh; min-height:100dvh; }
.st-key-login-page [data-testid="stColumn"] { display:flex; flex-direction:column; justify-content:center; padding:56px clamp(32px,5vw,88px); }
.st-key-login-page [data-testid="stColumn"] > [data-testid="stVerticalBlock"] { height:auto; flex:none; }
.st-key-login-page [data-testid="stColumn"]:last-child { background:var(--blue); }
.sv-login-hero img { display:block; width:min(100%,600px); height:auto; margin:0 0 clamp(36px,7vh,72px) -3.3%; }  /* el archivo trae un borde transparente: así el colibrí queda a ras del lema */
.sv-login-hero h1 { color:#fff !important; font-size:clamp(2rem,3.3vw,3.25rem) !important; font-weight:800 !important; line-height:1.1; letter-spacing:-.03em; max-width:17em; margin:0 !important; padding:0 !important; text-wrap:balance; }
.sv-login-links { display:flex; flex-wrap:wrap; gap:8px 28px; margin-top:clamp(32px,6vh,60px); }
.sv-login-links a { color:#fff !important; font-size:.9375rem; font-weight:600; text-decoration:underline; text-decoration-color:rgba(255,255,255,.4); text-underline-offset:5px; padding:6px 0; }
.sv-login-links a:hover { text-decoration-color:#fff; }
.st-key-quickadd .stFormSubmitButton > button { padding-inline:.5rem; }
.sv-login-panel h2 { color:#fff !important; font-size:clamp(2.25rem,3.4vw,3.25rem) !important; font-weight:800 !important; line-height:1.05; letter-spacing:-.03em; margin:0 0 16px 0 !important; padding:0 !important; }
.sv-login-panel p, .sv-login-help { color:#fff; font-size:1.0625rem; line-height:1.5; max-width:26em; margin:0; }
.sv-login-help { font-size:.9375rem; }
.st-key-login-go { margin:20px 0 12px; }
.st-key-login-go .stButton > button { width:100%; min-height:64px; background:#fff; color:#0D1117; border:2px solid #fff; border-radius:12px; box-shadow:none; }
.st-key-login-go .stButton > button p { font-size:1.125rem; font-weight:800; color:inherit; }
.st-key-login-go .stButton > button:hover { background:#0D1117; border-color:#0D1117; color:#fff; }
.st-key-login-go .stButton > button:focus-visible, .sv-login-links a:focus-visible { outline:3px solid #fff; outline-offset:4px; border-radius:12px; }
@media (max-width:800px) {
  .st-key-login-page [data-testid="stHorizontalBlock"] { flex-direction:column; flex-wrap:nowrap; }
  .st-key-login-page [data-testid="stColumn"] { width:100% !important; min-width:0 !important; flex:none !important; padding:28px 24px 40px; }
  .st-key-login-page [data-testid="stColumn"]:last-child { flex:1 0 auto !important; justify-content:flex-start; }
  .sv-login-hero img { width:min(100%,300px); margin:0 0 20px -10px; } .sv-login-links { margin-top:28px; } }
.sv-kicker { font-size:.75rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:var(--blue); margin:.4rem 0 .2rem 0; }

@media (max-width:900px) { .sv-cal .day { min-height:84px; } .sv-cal .ev { font-size:.6875rem; padding:2px 4px; } }
@media (max-width:800px) { .block-container { padding:1rem .8rem; } .sv-hero h2 { font-size:1.35rem !important; }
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
[data-testid="stColumn"]:has([data-testid="stMetric"]) :is([data-testid="stVerticalBlock"], [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stElementContainer"]:has([data-testid="stMetric"]), [data-testid="stMetric"]) { height:100%; }
[data-testid="stMetricValue"], .sv-stat .n, .sv-card .v, table.sv-table td { font-variant-numeric:tabular-nums; }
table.sv-table thead th { white-space:normal; overflow:visible; text-overflow:clip; line-height:1.3; vertical-align:bottom; word-break:normal; overflow-wrap:normal; }
table.sv-table td .sv-pill { max-width:none; overflow:visible; }
[data-testid="stButtonGroup"], [data-testid="stButtonGroup"] > div { flex-wrap:wrap; }
[data-testid="stButtonGroup"] button:is([aria-checked="true"], [aria-pressed="true"], [kind$="Active"]) { background:var(--blue) !important; border-color:var(--blue) !important; color:#fff !important; }
[data-testid="stButtonGroup"] button:is([aria-checked="true"], [aria-pressed="true"], [kind$="Active"]) * { color:#fff !important; }
[data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [data-testid="stRadio"] > div, [data-testid="stSidebar"] [role="radiogroup"], [data-testid="stSidebar"] [role="radiogroup"] > div { width:100%; }
[data-testid="stSidebar"] [role="radiogroup"] label { display:flex !important; }
[class*="st-key-nav-"] [data-testid="stElementContainer"] { width:100% !important; }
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
[data-testid="stSidebarCollapseButton"] button, [data-testid="stSidebarCollapseButton"] span { color:#E2E8F0 !important; }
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
.doc-card .ic.w { background:#F1F4F9; color:#1D4ED8; } .doc-card .ic.x { background:#E3F6EA; color:#15803D; }
.doc-card .t { font-weight:700; font-size:.9375rem; line-height:1.3; color:var(--ink); display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.doc-card .m { color:var(--muted); font-size:.75rem; margin-top:3px; }
.doc-page { background:#fff; border:1px solid var(--line); border-radius:12px; box-shadow:var(--sh); padding:40px 48px; max-height:70vh; overflow:auto;
  font-family:'Inter', serif; font-size:.875rem; line-height:1.6; color:#1F2A44; }
.doc-page h1 { font-size:1.25rem !important; margin:.2rem 0 .6rem 0 !important; } .doc-page h2 { font-size:1rem !important; margin:.8rem 0 .4rem 0 !important; }
.doc-page h3 { font-size:.9375rem !important; margin:.6rem 0 .3rem 0 !important; } .doc-page p { margin:0 0 .55rem 0; } .doc-page li { margin-left:1.1rem; }
[class*="st-key-docedit"] textarea { font-family:'Inter', system-ui, sans-serif !important; font-size:.875rem !important; line-height:1.6 !important; }
/* ---- Encabezado de página: título a la izquierda, acciones principales a la derecha ---- */
.st-key-pagehead { background:var(--grafito); border:1px solid #2D3441; border-radius:16px; box-shadow:var(--sh-sm); padding:12px 20px;
  margin-bottom:.9rem; position:relative; overflow:hidden; }
.st-key-pagehead [data-testid="stMarkdownContainer"] { margin-bottom:0 !important; }
@media (min-width:801px) and (max-width:1380px) { .st-key-pagehead:has(.st-key-pageactions button) .sub { display:none; } }
.st-key-pagehead { padding:16px 20px; }
.st-key-pagehead::before { content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:linear-gradient(180deg,var(--green),var(--blue)); }
.sv-head.flat { background:none; border:none; box-shadow:none; padding:0; margin:0; }
.sv-head.flat::before { display:none; }
.st-key-pageactions [data-testid="stHorizontalBlock"] { justify-content:flex-end; }
.st-key-pageactions .stButton > button { white-space:nowrap; }
/* ---- Menú lateral agrupado ---- */
[class*="st-key-nav-"] [role="radiogroup"] > :first-child, [class*="st-key-nav-"] [role="radiogroup"] > :nth-child(5) { margin-top:26px !important; position:relative; overflow:visible; }
[class*="st-key-nav-"] [role="radiogroup"] > :first-child::before, [class*="st-key-nav-"] [role="radiogroup"] > :nth-child(5)::before {
  position:absolute; top:-20px; left:12px; font-size:.6875rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; color:#A9B4C6; pointer-events:none; }
[class*="st-key-nav-"] [role="radiogroup"] > :first-child::before { content:"Trabajo"; }
.st-key-nav-leader [role="radiogroup"] > :nth-child(5)::before { content:"Dirección"; }
.st-key-nav-employee [role="radiogroup"] > :nth-child(5)::before { content:"Personal"; }
/* ---- Inicio compacto y selector de vista con aspecto de pestañas ---- */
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
.sv-head-side .ico { width:44px; height:44px; border-radius:12px; display:grid; place-items:center; background:var(--blue); flex:none; }
.sv-head-side .ico .msi { font-size:1.5rem; color:#fff; }
.sv-head-side .kick { margin:0; font-size:.75rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; color:var(--green); }
.sv-head-mid { text-align:center; }
.sv-head-mid h1 { margin:0 !important; padding:0 !important; font-size:1.5rem !important; font-weight:900 !important; letter-spacing:-.03em; line-height:1.15; color:#fff !important; }
.sv-head-mid .sub { margin:.2rem 0 0 0; color:#CBD5E1; font-size:.875rem; }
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
[data-testid="stMetric"] { display:flex; flex-direction:column; align-items:center; text-align:center; }
[data-testid="stMetric"]::before { left:0; right:0; top:0; bottom:auto; width:auto; height:4px; }
[data-testid="stMetric"] > div, [data-testid="stMetricLabel"], [data-testid="stMetricValue"], [data-testid="stMetricDelta"] { width:100%; justify-content:center; text-align:center; }
[data-testid="stMetricLabel"] p, [data-testid="stMetricLabel"] div { justify-content:center; text-align:center; width:100%; }
[data-testid="stMetricLabel"] { display:flex !important; }
[data-testid="stMetricDelta"] { background:none !important; }
[data-testid="stHeaderActionElements"] { display:none !important; }
[data-testid="stCaptionContainer"] { text-align:center; }
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] { text-align:center; width:100%; }
[data-testid="stForm"] [data-testid="stCaptionContainer"], [data-testid="stDialog"] [data-testid="stCaptionContainer"] { text-align:left; }
.sv-stat { align-items:center; text-align:center; }
.kb-col { justify-content:center; gap:10px; }
.sv-card { text-align:center; }
table.sv-table th, table.sv-table td, table.sv-table .num, table.sv-table th.num { text-align:center; }
table.sv-table th:first-child, table.sv-table td:first-child { text-align:left; }
table.sv-table .sv-person { justify-content:center; }
table.sv-table th, table.sv-table td { border-left:none !important; border-right:none !important; }
table.sv-table .sv-person span:last-child { white-space:normal; line-height:1.2; }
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
.sv-cal-title { text-align:center; }
/* ---- Lista de datos: filas de lectura con sus acciones a la derecha (en lugar de cuadrículas) ---- */
[class*="st-key-dt-"] [data-testid="stMarkdownContainer"] { margin:0 !important; }
[class*="st-key-dt-"] { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); box-shadow:var(--sh-sm); overflow:hidden; gap:0 !important; margin-bottom:.4rem; }
[class*="st-key-dr-"] { padding:9px 14px; gap:10px !important; border-top:1px solid #EEF2F7; transition:background .15s ease; flex-wrap:nowrap !important; }
[class*="st-key-dr-"]:hover { background:#F8FAFF; }
[class*="st-key-dr-"] [data-testid="stMarkdownContainer"] { margin:0 !important; }
[class*="st-key-dr-"] [data-testid="stElementContainer"]:has([data-testid="stMarkdown"]) { min-width:0; flex:1 1 auto; }
[class*="st-key-dr-"] .stButton > button { min-height:2.1rem; padding:.25rem .6rem; box-shadow:none; }
[class*="st-key-dr-"] .stButton > button:hover { transform:none; }
.dt-head { display:grid; gap:14px; padding:11px 14px; background:var(--surface2); min-height:40px; align-items:center; }
.dt-head span { font-size:.75rem; font-weight:700; color:var(--muted); text-align:center; }
.dt-head span:first-child { text-align:left; }
.dt-row { display:grid; gap:14px; align-items:center; font-size:.9rem; color:var(--ink); min-height:40px; font-variant-numeric:tabular-nums; }
.dt-row > div { min-width:0; text-align:center; overflow-wrap:anywhere; }
.dt-row > div:first-child { text-align:left; }
.dt-row .sv-person { justify-content:center; display:inline-flex; max-width:100%; }
.dt-row > div:first-child .sv-person { justify-content:flex-start; }
.dt-row.is-done { opacity:.6; } .dt-row.is-done .sv-title { text-decoration:line-through; }
.dt-row .sv-person span:last-child { white-space:normal; text-align:left; line-height:1.2; }
.dt-row .money { font-weight:700; white-space:nowrap; }
.dt-row .muted, .dt-row .sub { color:var(--muted); }
.dt-lab { display:none; }
.dt-foot { padding:10px 14px; border-top:1px solid #EEF2F7; text-align:center; color:var(--muted); font-size:.8rem; }
a.sv-wa { display:inline-flex; align-items:center; gap:6px; padding:5px 12px; border-radius:999px; background:#E7F6EE; color:#0B6B38 !important; font-weight:700; font-size:.8rem;
  text-decoration:none !important; white-space:nowrap; border:1px solid #BCE5CD; }
a.sv-wa:hover { background:var(--wa); color:#fff !important; }
[class*="st-key-wagocard-"] a { background:var(--wa) !important; border-color:var(--wa) !important; color:#fff !important; }
[class*="st-key-wago-"] a { background:#E7F6EE !important; border:1px solid #BCE5CD !important; color:#0B6B38 !important; border-radius:999px !important; box-shadow:none !important; min-height:2.1rem; padding:.2rem .7rem; font-weight:700; }
[class*="st-key-wago-"] a p { font-size:.8125rem !important; font-weight:700; white-space:nowrap; }
[class*="st-key-wago-"] a:hover { background:var(--wa) !important; color:#fff !important; }
[class*="st-key-wacard-"] { background:var(--surface); }
[class*="st-key-wagocard-"] { justify-content:center; }
[class*="st-key-quickadd"] { background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); box-shadow:var(--sh-sm); padding:14px 16px 16px; }
[class*="st-key-quickadd"] [data-testid="stForm"] { border:none; padding:0; }
.wa-bubble { background:#F1FAF5; border:1px solid #CFEBDC; border-radius:14px 14px 14px 4px; padding:12px 15px; font-size:.875rem; line-height:1.5; color:var(--ink); margin:.1rem 0 .5rem; }
.sv-form-title { font-weight:800; font-size:1.05rem; color:var(--ink); margin:-.4rem 0 .3rem; }
.sv-group { display:flex; align-items:center; justify-content:center; gap:9px; margin:1rem 0 .1rem; font-weight:800; font-size:.98rem; color:var(--ink); }
.sv-group i { width:9px; height:9px; border-radius:50%; } .sv-group span { font-size:.75rem; font-weight:700; color:var(--muted); background:#EEF2F7; border-radius:999px; padding:1px 9px; }
@media (max-width:760px) {
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) { display:grid; grid-template-columns:1fr 1fr; gap:.6rem; }
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"] { min-width:0 !important; width:auto !important; }
  .st-key-quickacts [data-testid="stHorizontalBlock"] { display:grid; grid-template-columns:1fr 1fr; gap:.6rem; }
  .st-key-quickacts [data-testid="stColumn"] { min-width:0 !important; width:auto !important; }
  .st-key-quickacts button p { font-size:.8125rem; }
  [data-testid="stMetricValue"] { font-size:1.2rem; }
  [data-testid="stMain"] [data-testid="stButtonGroup"] button { padding-inline:9px !important; font-size:.8125rem !important; }
  .dt-head { display:none; }
  [class*="st-key-nolink-"] { display:none; }
  .st-key-pageactions .stButton, .st-key-pageactions [data-testid="stHorizontalBlock"] { justify-content:center; }
  .sv-head-side { justify-content:center; }
  .st-key-cal-nav { flex-wrap:nowrap !important; }
  [class*="st-key-dr-"] { align-items:flex-start !important; }
  .dt-row { display:flex; flex-wrap:wrap; gap:6px 12px; }
  .dt-row > div { text-align:left; } .dt-row > div:first-child { flex:1 0 100%; }
  .dt-row > div.dt-empty { display:none; }
  .dt-lab { display:inline; color:var(--muted); font-size:.75rem; margin-right:4px; }
  .sv-daily { width:auto; border-radius:12px; justify-content:center; text-align:center; }
  .block-container { padding-top:3.4rem !important; }
}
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


def hero(title, chips=()):
    """Saludo de Inicio: tarjeta grafito y centrada."""
    chip_html = "".join(f'<span class="sv-chip">{escape(c)}</span>' for c in chips)
    st.markdown(f'<div class="sv-hero"><h2>{escape(title)}</h2><div class="sv-chips">{chip_html}</div></div>', unsafe_allow_html=True)


def daily_message(message):
    """Mensaje del día, fijo arriba a la derecha (en celular va encima del contenido)."""
    st.markdown(f'<div class="sv-daily" role="note" title="Mensaje del día"><span class="msi" aria-hidden="true">wb_sunny</span><span>{escape(message)}</span></div>',
                unsafe_allow_html=True)


def group_title(label, count, tone="neutral"):
    """Título corto de un grupo dentro de una lista (Vencidas, Hoy…) con su conteo."""
    st.markdown(f'<div class="sv-group"><i style="background:{TONES[tone][3]}"></i>{escape(label)}<span>{int(count)}</span></div>', unsafe_allow_html=True)


def plan_card_html(name, tagline, for_whom, includes, price_text, tone="info"):
    """Tarjeta de un plan del catálogo (HTML escapado)."""
    color = TONES.get(tone, TONES["info"])[3]
    items = "".join(f"<li>{escape(item)}</li>" for item in includes)
    return (f'<div class="sv-plan" style="border-top:5px solid {color}"><div class="k" style="color:{color}">{escape(for_whom)}</div>'
            f'<div class="t">{escape(name)}</div><div class="m">{escape(tagline)}</div><div class="p">{escape(price_text)}</div>'
            f'<ul>{items}</ul></div>')


def badge(text_, color="#1D4ED8"):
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


def info_card(title, meta="", value="", accent="#1D4ED8"):
    st.markdown(
        f'<div class="sv-card" style="border-top:4px solid {accent}"><div class="t">{escape(title)}</div>'
        f'<div class="m">{escape(meta)}</div>' + (f'<div class="v">{escape(value)}</div>' if value else "") + "</div>", unsafe_allow_html=True)


def alert_html(level, text_, sub=""):
    color = ALERT_COLORS.get(level, "#1D4ED8")
    extra = f'<div class="sub">{escape(sub)}</div>' if sub else ""
    return (f'<div class="sv-alert"><span class="dot" style="background:{color};box-shadow:0 0 0 4px {color}22"></span>'
            f'<div><div class="tx">{escape(text_)}</div>{extra}</div></div>')


def alert_card(level, text_, sub=""):
    st.markdown(alert_html(level, text_, sub), unsafe_allow_html=True)


def stepper(current, total):
    bars = "".join(f'<span class="{"on" if i < current else ""}"></span>' for i in range(total))
    st.markdown(f'<div class="sv-step">{bars}</div>', unsafe_allow_html=True)


def login_hero_html():
    """Lado de marca de la portada: logo completo en blanco, lema y contacto."""
    links = (("Página web", WEB), ("WhatsApp", f"https://wa.me/{WHATSAPP}"), ("Instagram", INSTAGRAM))
    anchors = "".join(f'<a href="{url}" target="_blank" rel="noopener noreferrer">{label}</a>' for label, url in links)
    return (f'<div class="sv-login-hero"><img src="{data_uri(LOGO_WHITE_PATH)}" alt="{escape(BRAND_NAME)}">'
            f'<h1>{escape(LEMA)}</h1><div class="sv-login-links">{anchors}</div></div>')


def login_panel_html():
    """Lado de ingreso; el botón de Google lo pone Streamlit debajo."""
    return ('<div class="sv-login-panel"><h2>Entra a tu espacio</h2>'
            '<p>Ventas, calendario, equipo y finanzas de SAVA. Usa tu cuenta de Google autorizada.</p></div>')


def footer():
    st.markdown(footer_html(), unsafe_allow_html=True)


def footer_html():
    """Tarjeta de SAVA: logo oficial en blanco, nombre, lema, web y botones de WhatsApp e Instagram (misma de los programas de clientes)."""
    return (
        f'<div class="sv-foot"><div class="id"><img class="logo" src="{data_uri(CARD_LOGO_PATH)}" alt="Logo de SAVA">'
        f'<div class="txt"><b>SAVA Software</b><span class="lema">{escape(LEMA)}</span>'
        f'<a class="web" href="{WEB}" target="_blank" rel="noopener noreferrer">savasoftware.streamlit.app</a></div></div>'
        f'<div class="btns"><a class="wa" href="https://wa.me/{WHATSAPP}" target="_blank" rel="noopener noreferrer"><small>WhatsApp</small>Da clic aquí</a>'
        f'<a class="ig" href="{INSTAGRAM}" target="_blank" rel="noopener noreferrer"><small>Instagram</small>Da clic aquí</a></div></div>'
    )
