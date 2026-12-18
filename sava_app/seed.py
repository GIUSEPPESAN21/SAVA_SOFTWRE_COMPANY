"""Carga inicial de los datos de la empresa (equipo, parámetros, metas, tareas, reuniones y documentos).

    python -m sava_app.seed --folder "C:\\ruta\\SAVA SOFTWARE"                 # vista previa, no escribe
    python -m sava_app.seed --folder "..." --apply                              # escribe en la base privada

Fuente de verdad: los contratos CPS (nombre, contrato, área, honorarios y, si están diligenciados, correo y datos
personales), el Plan de Empresa y el Plan Comercial. NO inventa nada: lo que el contrato no trae (correo, cédula…)
queda vacío; un correo faltante se reemplaza por un marcador ``pendiente-…@sava.invalid`` (dominio inexistente) que la
dirección corrige después en Equipo. Los datos personales se guardan CIFRADOS (``security.data_key``).
Es idempotente: ejecutarlo dos veces no duplica filas ni archivos.
"""
import argparse
import re
import sys
from pathlib import Path

from sava_app import rules
from sava_app.crypto import CRYPTO_VERSION, encrypt_fields
from sava_app.data import append_audit, append_unique, cot_now, new_id
from sava_app.github_store import StoreError
from sava_app.schema import (
    DOC_LEADER, DOC_TEAM, ROLE_EMPLOYEE, SYSTEM_USER_ID, normalize_role, text,
)

SYSTEM_ACTOR = {"id": SYSTEM_USER_ID, "nombre": "Sistema", "email": "", "rol": "Lider", "area": "", "system": True}
PERIOD = "2026-12"
PLACEHOLDER_DOMAIN = "sava.invalid"

# Plan de Empresa 2026 §9.1 (metas del 10 al 31 de diciembre por persona): (indicador, objetivo).
GOALS_START_DAY = 10
# Equipo vigente desde el 9-dic-2026: Alejandro (002) y Salomé (005); los demás contratos ya no están vigentes.
GOALS = {
    "002": [("Contactos", 25), ("Diagnósticos", 8), ("Propuestas", 3), ("Cierres", 1)],   # Alejandro (la licencia, con Joseph)
    "005": [("Contactos", 20), ("Diagnósticos", 6), ("Propuestas", 3), ("Cierres", 1), ("Publicaciones", 8)],  # Salomé (15 + 5 por redes; 2/semana)
    "LEADER": [("Contactos", 15), ("Diagnósticos", 6), ("Propuestas", 2), ("Cierres", 2)],  # Joseph (aliados y referidos)
}
# Plan de Empresa 2026 §9.3 (primeras entregas del reajuste del equipo)
KICKOFF_TASKS = {
    "002": "Recibir los prospectos de empresas pendientes, guion de demo de 20 minutos y lista de chequeo de instalación",
    "005": "Campaña de SAVA NFC en Instagram (sin precios en la pieza) y las publicaciones del kit diario hasta el 18 de diciembre",
}
KICKOFF_DUE = "2026-12-11"
# Plan Comercial §11 / Plan de Empresa §7: dos sesiones al mes (el horario exacto no está en los planes: se ajusta en el calendario)
SESSIONS = (("EVT-SESION-2026-12-12", "Sesión de mitad de mes", "2026-12-12T09:00", "2026-12-12T11:00",
             "Revisión del embudo frente a la meta (20 diagnósticos y 8 propuestas)."),
            ("EVT-SESION-2026-12-29", "Sesión de fin de mes", "2026-12-29T09:00", "2026-12-29T11:00",
             "Cierre del mes: ventas cobradas, comisiones y reserva."))
# (archivo relativo a la carpeta «SAVA SOFTWARE», visibilidad). Estructura de la carpeta desde el 9-dic-2026.
COMPANY_DOCS = (
    ("02 Para clientes/SAVA SOFTWARE - Portafolio de Servicios 2026.docx", DOC_TEAM),
    ("02 Para clientes/SAVA SOFTWARE - Portafolio de Servicios 2026.pdf", DOC_TEAM),
    ("02 Para clientes/SAVA SOFTWARE - Folleto 2026.pdf", DOC_TEAM),
    ("03 Contratos/SAVA - Plantilla Contrato de Prestación de Servicios 2026.docx", DOC_TEAM),
    ("03 Contratos/SAVA - Plantilla Contrato de Prestación de Servicios 2026.pdf", DOC_TEAM),
    ("01 Empresa/SAVA SOFTWARE - Plan de Empresa 2026.docx", DOC_LEADER), ("01 Empresa/SAVA SOFTWARE - Plan de Empresa 2026.pdf", DOC_LEADER),
    ("01 Empresa/SAVA - Modelo Financiero 2026.xlsx", DOC_LEADER), ("01 Empresa/SAVA - Modelo Financiero 2026.pdf", DOC_LEADER),
    ("01 Empresa/SAVA SOFTWARE - Historial 2025-2026.docx", DOC_LEADER),
)
# Carpeta de contratos: la actual («03 Contratos») o la anterior («Contratos 2026» dentro de la carpeta 2026).
CONTRACT_DIRS = ("03 Contratos", "Contratos 2026")
MAX_DOC_BYTES = 5 * 1024 * 1024


def safe_name(name):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "documento"
    return stem[-80:]


def user_id_for(number):
    return f"USR-CPS{number}"


def contracts_dir(folder):
    """Carpeta de contratos dentro de ``folder`` (la primera de ``CONTRACT_DIRS`` que exista)."""
    return next((Path(folder) / name for name in CONTRACT_DIRS if (Path(folder) / name).is_dir()), Path(folder) / CONTRACT_DIRS[0])


def contract_files(folder, pattern):
    """Contratos que cumplen ``pattern``, sin las copias marcadas como «original del contratista»."""
    return sorted(p for p in contracts_dir(folder).glob(pattern) if "original" not in p.stem.lower())


def read_contracts(folder):
    """Datos de cada contrato CPS (carpeta «03 Contratos»): nombre, área, inicio y, si existen, correo y datos personales."""
    from docx import Document
    out = []
    for path in contract_files(folder, "SAVA - Contrato 00*.docx"):
        match = re.search(r"Contrato (\d{3}) - ", path.name)
        if not match:
            continue
        document = Document(str(path))
        fields = {}
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if len(cells) >= 2 and cells[0] and cells[0] != cells[1]:
                    fields[cells[0]] = cells[1]

        def pick(prefix, fields=fields):
            return next((v for k, v in fields.items() if k.startswith(prefix)), "").strip()
        start = pick("Fecha de inicio")
        iso = ""
        parts = start.split("/")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            iso = f"{parts[2]}-{int(parts[1]):02d}-{int(parts[0]):02d}"
        fee = re.search(r"\$(\d{1,3}(?:\.\d{3})+)", pick("Honorarios"))
        out.append({
            "numero": match.group(1), "nombre": pick("Contratista"), "area": pick("Área"), "inicio": iso,
            "correo": pick("Correo").lower(), "honorarios": int(fee.group(1).replace(".", "")) if fee else 130000,
            "personal": {"cedula": pick("C.C."), "direccion": pick("Dirección"), "celular": pick("Celular"),
                         "medio_pago": pick("Medio de pago")},
        })
    return out


def document_rows(folder, leader_id, stamp):
    rows, skipped = [], []
    for index, (name, visibility) in enumerate(COMPANY_DOCS, start=1):
        path = Path(folder) / name
        if not path.is_file():
            skipped.append(f"{name} (no existe)")
            continue
        if path.stat().st_size > MAX_DOC_BYTES:
            skipped.append(f"{name} (supera 5 MB)")
            continue
        doc_id = f"DOC-EMP-{index:02d}"
        rows.append({
            "doc_id": doc_id, "venta_id": "", "tipo_documento": visibility, "nombre_archivo": path.name,
            "ruta_repo_privado": f"documentos/institucional/{doc_id}__{safe_name(path.name)}",
            "tamano_kb": max(1, -(-path.stat().st_size // 1024)), "subido_por_id": leader_id, "fecha_subida": stamp,
            "notas": "Carga inicial de la empresa", "_local": path,
        })
    for number in ("002", "005"):  # equipo vigente: Alejandro (002) y Salomé (005)
        for ext in ("docx", "pdf"):
            matches = contract_files(folder, f"SAVA - Contrato {number} - *.{ext}")
            if not matches:
                continue
            path = matches[0]
            doc_id = f"DOC-CPS{number}-{ext.upper()}"
            rows.append({
                "doc_id": doc_id, "venta_id": "", "tipo_documento": DOC_LEADER, "nombre_archivo": path.name,
                "ruta_repo_privado": f"documentos/institucional/{doc_id}__{safe_name(path.name)}",
                "tamano_kb": max(1, -(-path.stat().st_size // 1024)), "subido_por_id": leader_id, "fecha_subida": stamp,
                "notas": f"Contrato SAVA-CPS-2026-{number} (solo dirección)", "_local": path})
    return rows, skipped


def apply_to_sheets(sheets, contracts, docs, key, stamp):
    """Aplica la carga sobre las hojas (idempotente). Devuelve un resumen de lo que se agregó."""
    summary = {"parametros": 0, "personas": 0, "datos_cifrados": 0, "metas": 0, "tareas": 0, "reuniones": 0, "documentos": 0}
    users = sheets["1_Usuarios"]
    leaders = users[users["rol"].map(normalize_role) == "Lider"]
    if leaders.empty:
        raise StoreError("No hay ninguna persona Líder registrada: ingresa primero a la app con la cuenta de administrador.")
    leader = leaders.iloc[0]
    leader_id = text(leader["user_id"])

    params = sheets["0_Parametros"]
    present = {text(k) for k in params["clave"]}
    for param_key, (value, description) in rules.PARAMETER_DEFAULTS.items():
        if param_key not in present:
            params = append_unique(params, "clave", {"clave": param_key, "valor": value, "descripcion": description})
            summary["parametros"] += 1
    start_key = f"metas.dia_inicio.{PERIOD}"  # el plan de diciembre corre del 10 al 31: el ritmo se mide desde el 10
    if start_key not in present:
        params = append_unique(params, "clave", {"clave": start_key, "valor": str(GOALS_START_DAY),
                                                 "descripcion": f"Día en que arrancan las metas de {PERIOD} (ritmo)"})
        summary["parametros"] += 1
    sheets["0_Parametros"] = params

    if not text(leader["area"]):
        users = users.astype(object)
        users.loc[users["user_id"].map(text) == leader_id, "area"] = "Dirección y estrategia"
    existing_emails = {text(e).lower() for e in users["correo"]}
    for contract in contracts:
        uid = user_id_for(contract["numero"])
        email = contract["correo"] if "@" in contract["correo"] else f"pendiente-cps{contract['numero']}@{PLACEHOLDER_DOMAIN}"
        if (users["user_id"].map(text) == uid).any():
            continue
        if email in existing_emails:
            continue  # esa persona ya está registrada con otro ID: no se duplica
        users = append_unique(users, "user_id", {
            "user_id": uid, "nombre_completo": contract["nombre"], "contrato_cps": f"SAVA-CPS-2026-{contract['numero']}",
            "rol": ROLE_EMPLOYEE, "area": contract["area"], "correo": email, "password_hash": "",
            "horas_mes_base": 10, "activo": True, "honorarios_mes_cop": contract["honorarios"],
            "fecha_inicio": contract["inicio"], "fecha_baja": ""})
        existing_emails.add(email)
        summary["personas"] += 1
    sheets["1_Usuarios"] = users

    present_ids = {text(v) for v in sheets["1_Usuarios"]["user_id"]}
    personal = sheets["10_Personal_Confidencial"]
    for contract in contracts:
        uid = user_id_for(contract["numero"])
        fields = {k: v for k, v in contract["personal"].items() if v}
        if uid not in present_ids or not fields or (personal["user_id"].map(text) == uid).any():
            continue
        personal = append_unique(personal, "user_id", {
            "user_id": uid, "datos_cifrados": encrypt_fields(key, fields), "version_cifrado": CRYPTO_VERSION,
            "actualizado_por_id": leader_id, "actualizado_en": stamp})
        summary["datos_cifrados"] += 1
    sheets["10_Personal_Confidencial"] = personal

    owner = lambda number: leader_id if number == "LEADER" else user_id_for(number)  # noqa: E731
    goals = sheets["9_Metas"]
    for number, items in GOALS.items():
        if owner(number) not in present_ids:
            continue  # solo se asignan metas a personas que existen
        for indicator, target in items:
            meta_id = f"MET-{PERIOD}-{owner(number)}-{indicator[:4].upper()}"
            before = len(goals)
            goals = append_unique(goals, "meta_id", {"meta_id": meta_id, "user_id": owner(number), "periodo": PERIOD,
                                                       "indicador": indicator, "objetivo": target, "logrado": 0,
                                                       "actualizado_en": stamp[:10]})
            summary["metas"] += len(goals) - before
    sheets["9_Metas"] = goals

    tasks = sheets["3_Tareas"]
    for number, title in KICKOFF_TASKS.items():
        if user_id_for(number) not in present_ids:
            continue
        before = len(tasks)
        tasks = append_unique(tasks, "tarea_id", {
            "tarea_id": f"TSK-ARRANQUE-{number}", "titulo": title, "descripcion": "Entrega de los primeros 15 días (Plan de Empresa §6.2).",
            "estado": "Pendiente", "prioridad": "Alta", "asignado_a_id": user_id_for(number), "creado_por_id": leader_id,
            "fecha_asignacion": stamp[:10], "fecha_limite": KICKOFF_DUE, "es_hora_extra": False,
            "comentarios": "Carga inicial: fecha límite antes de la sesión del 12 de diciembre."})
        summary["tareas"] += len(tasks) - before
    sheets["3_Tareas"] = tasks

    events = sheets["6_Calendario_Eventos"]
    for event_id, title, start, end, notes in SESSIONS:
        before = len(events)
        events = append_unique(events, "evento_id", {
            "evento_id": event_id, "tipo_evento": "Sesión Quincenal Equipo", "titulo": title, "responsable_id": leader_id,
            "fecha_inicio_iso": start, "fecha_fin_iso": end, "modalidad": "Virtual", "estado": "Programada", "notas_resultado": notes})
        summary["reuniones"] += len(events) - before
    sheets["6_Calendario_Eventos"] = events

    documents = sheets["4_Documentos_Venta"]
    for row in docs:
        before = len(documents)
        documents = append_unique(documents, "doc_id", {k: v for k, v in row.items() if not k.startswith("_")} | {"subido_por_id": leader_id})
        summary["documentos"] += len(documents) - before
    sheets["4_Documentos_Venta"] = documents
    append_audit(sheets, SYSTEM_USER_ID, "carga_inicial", "empresa", "carga inicial de datos de la empresa",
                 "Equipo, parámetros, metas, tareas, reuniones y documentos institucionales", new_id("LOG"), stamp)
    return summary


def _utf8_console():
    """La consola de Windows (cp1252) falla con acentos o símbolos: se fuerza UTF-8 con reemplazo."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def run(store, folder, key, apply=False, out=print):
    contracts = read_contracts(folder)
    stamp = cot_now()
    docs, skipped = document_rows(folder, "PENDIENTE", stamp)
    out(f"Contratos leídos: {len(contracts)} - " + ", ".join(f"{c['numero']} {c['nombre']}" for c in contracts))
    for contract in contracts:
        filled = [k for k, v in contract["personal"].items() if v]
        out(f"   {contract['numero']}: correo {'del contrato' if '@' in contract['correo'] else 'PENDIENTE (marcador)'}; "
            f"datos personales {('cifrados: ' + ', '.join(filled)) if filled else 'no diligenciados'}")
    out(f"Documentos de la empresa: {len(docs)} a subir; omitidos: {skipped or 'ninguno'}")
    sandbox_copy = {name: frame.copy() for name, frame in store.load().items()}
    probe = apply_to_sheets(sandbox_copy, contracts, [dict(r) for r in docs], key, stamp)
    out(f"Se agregarían (sobre lo ya existente): {probe}")
    if not apply:
        out("Vista previa: no se escribió nada. Usa --apply para cargar.")
        return probe
    from sava_app.data import write_multi
    all_users = store.load()["1_Usuarios"]
    leader_id = text(all_users[all_users["rol"].map(normalize_role) == "Lider"].iloc[0]["user_id"])
    docs, _ = document_rows(folder, leader_id, stamp)
    for row in docs:
        store.put_document(row["ruta_repo_privado"], row["_local"].read_bytes(), "Cargar documento institucional")
    result = {}

    def mutate(sheets, fresh_user):
        result.update(apply_to_sheets(sheets, contracts, docs, key, stamp))

    write_multi(store, SYSTEM_ACTOR, mutate, "carga inicial de la empresa", "empresa", "Carga inicial de datos de la empresa",
                modulo="carga_inicial")
    out(f"Carga completada: {result}")
    return result


def main(argv=None):
    _utf8_console()
    import tomllib
    from sava_app.github_store import GitHubWorkbookStore
    parser = argparse.ArgumentParser(prog="sava_app.seed")
    parser.add_argument("--folder", required=True)
    parser.add_argument("--secrets", default=".streamlit/secrets.toml")
    parser.add_argument("--repository")
    parser.add_argument("--branch")
    parser.add_argument("--use-gh-token", action="store_true", help="usa el token de `gh auth token` (para el sandbox)")
    parser.add_argument("--temp-key", action="store_true", help="genera una clave de cifrado temporal (solo sandbox)")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    secrets = tomllib.loads(Path(args.secrets).read_text(encoding="utf-8")) if Path(args.secrets).is_file() else {}
    github, security = secrets.get("github", {}), secrets.get("security", {})
    if args.use_gh_token:
        import subprocess
        token = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    else:
        token = github.get("database_token", "")
    key = security.get("data_key", "")
    if args.temp_key:
        from sava_app.crypto import generate_key
        key = generate_key()
    if not token or not key:
        print("Faltan database_token o security.data_key (o usa --use-gh-token/--temp-key en el sandbox).")
        return 1
    store = GitHubWorkbookStore(token, args.repository or github.get("database_repository"),
                                github.get("workbook_path", "data/sava_company.xlsx"), args.branch or github.get("database_branch"))
    try:
        store.verify_private_repository(require_push=False)
        run(store, args.folder, key, apply=args.apply)
    except StoreError as exc:
        print(f"ERROR: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
