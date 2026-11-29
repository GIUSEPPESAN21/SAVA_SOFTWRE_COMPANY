"""Perfil maestro (solo Líderes): auditoría, equipo, liquidación/cierre mensual y administración."""
from datetime import date

import pandas as pd
import streamlit as st

from sava_app import auth, insights, monthly, payroll, personal, rules, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError
from sava_app.data import DataError, append_unique, replace_values, verify_log_chain, write_audit, write_change
from sava_app.schema import (
    ROLES, SCHEMA_VERSION, META_INDICATORS, serialize_workbook, text, to_number, truthy,
)
from sava_app.ui import active_users, attempt, cop, form_key, kpi_row, pending_id, person_name, show_table, today


# --- Auditoría ----------------------------------------------------------------------------

def audit_view(ctx):
    data, users = ctx.data, ctx.data["1_Usuarios"]
    log = data["7_Log_Trazabilidad"].copy()
    st.caption("Registro de todo lo que hace cada persona. Cada fila queda encadenada con un hash: editar o borrar filas se DETECTA "
               "(no se impide: quien tenga permiso de escritura en el repositorio privado podría recalcular la cadena).")
    tab_log, tab_activity, tab_integrity = st.tabs(["Bitácora", "Actividad por persona", "Integridad"])
    tab_log.__enter__()
    left, middle, right = st.columns(3)
    names = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    who = left.multiselect("Persona", list(names), format_func=lambda v: names.get(v, v))
    modules = sorted({text(v) for v in log["modulo"] if text(v)})
    what = middle.multiselect("Módulo", modules)
    needle = right.text_input("Acción o detalle contiene")
    if who:
        log = log[log["usuario_id"].map(text).isin(who)]
    if what:
        log = log[log["modulo"].map(text).isin(what)]
    if needle.strip():
        n = needle.strip().lower()
        log = log[log.apply(lambda r: n in (text(r["accion"]) + " " + text(r["detalle_cambio"])).lower(), axis=1)]
    log = log.assign(_t=log["timestamp_cot"].map(text)).sort_values("_t", ascending=False)
    view = log.head(500).copy()
    view["Persona"] = view["usuario_id"].map(lambda v: names.get(text(v), text(v)))
    st.write(f"{len(log)} registros (se muestran los 500 más recientes).")
    show_table(view, ["timestamp_cot", "Persona", "modulo", "accion", "entidad_id", "detalle_cambio"],
               {"timestamp_cot": "Fecha (COT)", "modulo": "Módulo", "accion": "Acción", "entidad_id": "Entidad", "detalle_cambio": "Detalle"})
    st.download_button("Descargar bitácora filtrada (CSV)", log.drop(columns="_t").to_csv(index=False).encode("utf-8"),
                       file_name=f"bitacora-sava-{today().isoformat()}.csv", mime="text/csv")
    tab_log.__exit__(None, None, None)
    tab_activity.__enter__()
    theme.section("Últimos 30 días")
    recent = data["7_Log_Trazabilidad"]
    cutoff = (today().toordinal() - 30)
    recent = recent[recent["timestamp_cot"].map(lambda v: bool(text(v)) and date.fromisoformat(text(v)[:10]).toordinal() >= cutoff).astype(bool)]
    if recent.empty:
        st.caption("Sin actividad reciente.")
    else:
        activity = recent.groupby("usuario_id").size().rename("Acciones").reset_index()
        activity["Persona"] = activity["usuario_id"].map(lambda v: names.get(text(v), text(v)))
        st.dataframe(activity[["Persona", "Acciones"]].sort_values("Acciones", ascending=False), hide_index=True)
    tab_activity.__exit__(None, None, None)
    tab_integrity.__enter__()
    st.markdown("Cada fila de la bitácora guarda el hash de la anterior: si alguien edita o borra filas, la cadena deja de coincidir.")
    if st.button("Verificar cadena de hashes", type="primary"):
        ok, verified, message = verify_log_chain(data)
        (st.success if ok else st.error)(f"{message} Filas verificadas: {verified}.")
    tab_integrity.__exit__(None, None, None)


# --- Equipo --------------------------------------------------------------------------------

def team_view(ctx):
    data, user = ctx.data, ctx.user
    users = data["1_Usuarios"]
    tab_people, tab_add, tab_manage = st.tabs(["Personas", "Agregar persona", "Gestionar una persona"])
    tab_people.__enter__()
    team = users.drop(columns=["password_hash"]).copy()
    team["honorarios_mes_cop"] = team["honorarios_mes_cop"].map(lambda v: cop(to_number(v)) if to_number(v) else "")
    team["activo"] = team["activo"].map(lambda v: "Sí" if truthy(v) else "No")
    show_table(team, ["user_id", "nombre_completo", "rol", "area", "contrato_cps", "honorarios_mes_cop", "fecha_inicio", "fecha_baja", "activo"],
               {"user_id": "ID", "nombre_completo": "Nombre", "rol": "Rol", "area": "Área", "contrato_cps": "Contrato",
                "honorarios_mes_cop": "Honorarios/mes", "fecha_inicio": "Inicio", "fecha_baja": "Baja", "activo": "Activo"})
    tab_people.__exit__(None, None, None)
    parameters = rules.read_parameters(data["0_Parametros"])
    with tab_add:
        with st.form(form_key("user")):
            name, email = st.text_input("Nombre completo"), st.text_input("Correo OIDC (no se crean contraseñas)")
            role = st.selectbox("Rol", ROLES, index=1)
            area, contract = st.text_input("Área"), st.text_input("Contrato CPS (ej. SAVA-CPS-2026-007)")
            fee = st.number_input("Honorarios al mes (COP)", min_value=0.0, step=10000.0,
                                  value=float(to_number(parameters.get("contratista.honorarios_mes_cop")) or 130000.0))
            hours = st.number_input("Horas/mes base", min_value=0.0, max_value=300.0,
                                    value=float(to_number(parameters.get("contratista.horas_mes_base")) or 10.0))
            start = st.date_input("Fecha de inicio", value=today())
            if st.form_submit_button("Agregar"):
                normalized = email.strip().lower()
                if not name.strip() or "@" not in normalized:
                    st.error("Indica nombre y un correo válido.")
                else:
                    user_id = pending_id("user", "USR")

                    def add(frame):
                        if frame["correo"].map(lambda v: text(v).lower()).eq(normalized).any():
                            raise DataError("Ese correo ya está registrado.")
                        return append_unique(frame, "user_id", {
                            "user_id": user_id, "nombre_completo": name.strip()[:150], "contrato_cps": contract.strip()[:50],
                            "rol": role, "area": area.strip()[:100], "correo": normalized, "password_hash": "",
                            "horas_mes_base": hours, "activo": True, "honorarios_mes_cop": fee,
                            "fecha_inicio": start.isoformat(), "fecha_baja": ""})

                    if attempt(ctx, lambda: write_change(ctx.store, user, "1_Usuarios", add, "agregar usuario", user_id, f"Rol: {role}",
                                                         check=lambda s, f: auth.check_leader(f)), clear="user", ok="Persona agregada"):
                        st.rerun()
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    if not people:
        return
    tab_manage.__enter__()
    target = st.selectbox("Persona", list(people), format_func=people.get, key="manage-target")
    row = users[users["user_id"].map(text) == target].iloc[0]
    st.caption(f"{text(row['rol'])} · {'activa' if truthy(row['activo']) else 'sin acceso'}")
    _edit_person(ctx, row)
    _confidential(ctx, target, people[target])
    _offboarding(ctx, target, people, row)
    tab_manage.__exit__(None, None, None)


def _edit_person(ctx, row):
    target = text(row["user_id"])
    with st.expander("Editar datos laborales"):
        with st.form(f"edit-{target}"):
            area = st.text_input("Área", value=text(row["area"]))
            contract = st.text_input("Contrato CPS", value=text(row["contrato_cps"]))
            fee = st.number_input("Honorarios al mes (COP)", min_value=0.0, step=10000.0, value=float(to_number(row["honorarios_mes_cop"]) or 0.0))
            hours = st.number_input("Horas/mes base", min_value=0.0, max_value=300.0, value=float(to_number(row["horas_mes_base"]) or 0.0))
            current_email = text(row["correo"]).lower()
            email = st.text_input("Correo de Google (para iniciar sesión)", value=current_email,
                                  help="Mientras tenga un correo «pendiente-…@sava.invalid», esa persona no puede entrar a la app.")
            if st.form_submit_button("Guardar cambios"):
                new_email = email.strip().lower()
                if "@" not in new_email or " " in new_email:
                    st.error("Escribe un correo válido.")
                    return
                changes = {"area": area.strip()[:100], "contrato_cps": contract.strip()[:50], "honorarios_mes_cop": fee,
                           "horas_mes_base": hours, "correo": new_email}

                def update(frame):
                    if new_email != current_email and frame["correo"].map(lambda v: text(v).lower()).eq(new_email).any():
                        raise DataError("Ese correo ya está registrado en otra persona.")
                    return replace_values(frame, "user_id", target, changes)

                if attempt(ctx, lambda: write_change(
                        ctx.store, ctx.user, "1_Usuarios", update, "editar persona", target, "Datos laborales y correo",
                        check=lambda s, f: auth.check_leader(f)), ok="Cambios guardados"):
                    st.rerun()


def _confidential(ctx, target, name):
    key = ctx.config.data_key
    with st.expander("Datos confidenciales (cifrados)"):
        if not key:
            st.warning("Falta security.data_key en Secrets: sin clave no se guardan ni se muestran datos confidenciales. "
                       "Genérala con `python -m sava_app.cli genkey` y guarda una copia fuera de la nube.")
            return
        st.caption("Se guardan cifrados (Fernet). Cada consulta de un líder queda en la bitácora. El historial de Git conserva versiones previas cifradas.")
        state_key = f"_conf_{target}"
        if st.button("Ver / editar datos", key=f"conf-open-{target}"):
            try:
                st.session_state[state_key] = personal.read_personal(ctx.data, key, ctx.config.previous_keys, target, ctx.user)
                attempt(ctx, lambda: personal.log_personal_view(ctx.store, ctx.user, target))
            except (CryptoError, auth.AccessError) as exc:
                st.error(str(exc))
        if state_key not in st.session_state:
            return
        current = st.session_state[state_key]
        with st.form(f"conf-form-{target}"):
            values = {k: st.text_input(label, value=current.get(k, ""), key=f"conf-{target}-{k}") for k, label in PERSONAL_FIELDS}
            if st.form_submit_button("Guardar (cifrado)"):
                if attempt(ctx, lambda: personal.save_personal(ctx.store, ctx.user, key, target, values), ok=f"Datos de {name} guardados"):
                    st.session_state[state_key] = values


def _offboarding(ctx, target, people, row):
    user = ctx.user
    if target == user["id"]:
        st.caption("No puedes dar de baja ni eliminar tu propia cuenta.")
        return
    others = {k: v for k, v in people.items() if k not in (target,) and truthy(ctx.data["1_Usuarios"].loc[ctx.data["1_Usuarios"]["user_id"].map(text) == k, "activo"].iloc[0])}
    with st.expander("Baja o eliminación"):
        reassign = st.selectbox("Pasar sus tareas abiertas a", [""] + list(others), format_func=lambda v: others.get(v, "— (no tiene tareas abiertas) —"), key=f"reassign-{target}")
        if truthy(row["activo"]):
            if st.button("Dar de baja (sin acceso, conserva su historial)", key=f"baja-{target}"):
                if attempt(ctx, lambda: personal.deactivate_user(ctx.store, user, target, reassign), ok="Baja registrada"):
                    st.rerun()
        else:
            if st.button("Reactivar cuenta", key=f"react-{target}"):
                if attempt(ctx, lambda: personal.reactivate_user(ctx.store, user, target), ok="Cuenta reactivada"):
                    st.rerun()
        st.markdown("**Eliminación definitiva** (anonimiza la cuenta, borra sus datos confidenciales y metas; conserva pagos y liquidaciones).")
        confirmation = st.text_input(f"Para confirmar escribe: ELIMINAR {target}", key=f"erase-confirm-{target}")
        if st.button("Eliminar definitivamente", key=f"erase-{target}", type="primary"):
            if attempt(ctx, lambda: personal.erase_user(ctx.store, user, target, reassign, confirmation), ok="Persona eliminada"):
                st.rerun()
        st.caption("El historial de Git del repo privado conserva versiones anteriores; borrarlas del todo requiere reescribir historia (procedimiento aparte).")


# --- Liquidación y cierre mensual ----------------------------------------------------------

def payroll_view(ctx):
    data = ctx.data
    today_ = today()
    periods = [f"{(today_.year * 12 + today_.month - 1 - i) // 12:04d}-{(today_.year * 12 + today_.month - 1 - i) % 12 + 1:02d}" for i in range(12)]
    period = st.selectbox("Periodo", periods)
    closed = {text(r["periodo"]): r for _, r in data["11_Cierres_Mensuales"].iterrows()}
    st.info("SAVA no factura ante la DIAN. Los valores salen de 0_Parametros y de los pagos registrados; "
            "se paga junto con los honorarios del último día hábil, con el contrato como fuente (cláusulas sexta y séptima).")
    if period in closed:
        _closed_period(ctx, period, closed[period])
    else:
        _open_period(ctx, period)
    _annual_cap(ctx)


def _open_period(ctx, period):
    data = ctx.data
    try:
        result = payroll.liquidate(data, period)
    except payroll.PayrollError as exc:
        st.warning(str(exc))
        st.caption("Administración → Parámetros → «Cargar parámetros base».")
        return
    s = result["resumen"]
    kpi_row([("Ventas (pago único)", cop(s["ventas_pago_unico_cop"]), None), ("CEO 60 %", cop(s["ceo_60_cop"]), None),
             ("Bolsa 40 %", cop(s["bolsa_40_cop"]), None), ("Reserva", cop(s["reserva_cop"]), None)])
    kpi_row([("Honorarios", cop(s["honorarios_cop"]), None), ("Comisiones", cop(s["comision_cop"]), None),
             ("Bono de equipo", cop(s["bono_equipo_cop"]), None), ("Queda al CEO", cop(s["queda_ceo_cop"]), None)])
    st.caption(f"SAVA Care del mes (no comisiona): {cop(s['ingreso_care_cop'])}")
    for warning in result["advertencias"]:
        st.warning(warning)
    rows = pd.DataFrame(result["filas"]).rename(columns={
        "nombre": "Persona", "honorarios_cop": "Honorarios", "comision_cop": "Comisión", "bono_equipo_cop": "Bono equipo",
        "horas_extra_cop": "Horas extra", "total_cop": "Total"})
    if not rows.empty:
        shown = rows.drop(columns="user_id").copy()
        for column in ("Honorarios", "Comisión", "Bono equipo", "Horas extra", "Total"):
            shown[column] = shown[column].map(cop)
        st.dataframe(shown, hide_index=True)
        st.download_button("Descargar liquidación (CSV)", rows.drop(columns="user_id").to_csv(index=False).encode("utf-8"),
                           file_name=f"liquidacion-{period}.csv", mime="text/csv")
    _close_month_box(ctx, period)


def _close_month_box(ctx, period):
    today_ = today()
    theme.section("Cierre mensual", "archiva el detalle y deja lo esencial")
    if period >= f"{today_.year:04d}-{today_.month:02d}":
        st.caption("Solo se puede cerrar un mes ya terminado.")
        return
    info = monthly.preview(ctx.data, period)
    if info["filas_a_archivar"]:
        st.write("Se archivarán en `archivo/%s.xlsx`: " % period + ", ".join(f"{n.split('_', 1)[1]}: {c}" for n, c in info["filas_a_archivar"].items()))
    else:
        st.write("No hay filas para archivar; se registrará el resumen y la liquidación.")
    st.caption("Antes de borrar del libro activo, el archivo se sube, se relee y se verifica. Si los datos cambian durante el cierre, se aborta sin borrar nada.")
    sure = st.checkbox("Entiendo que el detalle del mes se mueve al archivo y el libro activo queda con lo esencial", key=f"close-sure-{period}")
    if st.button(f"Cerrar {period}", type="primary", disabled=not sure, key=f"close-{period}"):
        result = attempt(ctx, lambda: monthly.close_month(ctx.store, ctx.user, period, today_))
        if result:
            st.success(f"Mes {period} cerrado. Archivo: {result['archivo']} ({result['bytes_archivo'] // 1024} KB).")
            st.balloons()


def _closed_period(ctx, period, close):
    st.success(f"Periodo cerrado el {text(close['cerrado_en'])[:10]} · archivo `{text(close['archivo_ruta'])}`")
    kpi_row([("Ventas (pago único)", cop(to_number(close["ventas_pago_unico_cop"]) or 0), None),
             ("Recaudo total", cop(to_number(close["recaudo_total_cop"]) or 0), None),
             ("Comisiones", cop(to_number(close["comisiones_cop"]) or 0), None),
             ("Reserva", cop(to_number(close["reserva_cop"]) or 0), None)])
    liq = ctx.data["12_Liquidaciones"]
    liq = liq[liq["periodo"].map(text) == period].copy()
    liq["Persona"] = liq["user_id"].map(lambda v: person_name(ctx.data["1_Usuarios"], v))
    show_table(liq, ["Persona", "honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop", "total_cop", "estado", "pagado_en"])
    if (liq["estado"].map(text) == "Calculada").any() and st.button("Marcar todas como pagadas", key=f"paid-{period}"):
        if attempt(ctx, lambda: monthly.mark_paid(ctx.store, ctx.user, period), ok="Liquidaciones marcadas como pagadas"):
            st.rerun()


def _annual_cap(ctx):
    parameters = rules.read_parameters(ctx.data["0_Parametros"])
    alert = rules.threshold_alert(ctx.data, parameters, today())
    theme.section("Tope anual", "3.500 UVT")
    if alert is None:
        st.caption("Carga los parámetros del tope para calcular la alerta.")
        return
    st.metric("Recaudado en el año", cop(alert["recaudado_cop"]), f"{alert['porcentaje']} % de {cop(alert['tope_cop'])}")
    st.progress(min(alert["porcentaje"] / 100, 1.0))
    st.caption("Pagos del año + meses ya cerrados. Informativo; confirma con tu contador.")


# --- Administración -----------------------------------------------------------------------

def admin_view(ctx):
    data, user = ctx.data, ctx.user
    tab_params, tab_goals, tab_diag = st.tabs(["Parámetros y precios", "Metas del equipo", "Diagnóstico y respaldo"])
    tab_params.__enter__()
    params = data["0_Parametros"]
    parameters = rules.read_parameters(params)
    missing = rules.missing_parameters(params)
    if missing:
        st.warning(f"Faltan {len(missing)} parámetros comerciales.")
        if st.button(f"Cargar parámetros base (v{rules.PARAMETERS_VERSION})"):
            def update(frame):
                for key in missing:
                    value, description = rules.PARAMETER_DEFAULTS[key]
                    frame = append_unique(frame, "clave", {"clave": key, "valor": value, "descripcion": description})
                return frame
            if attempt(ctx, lambda: write_change(ctx.store, user, "0_Parametros", update, "cargar parámetros", rules.PARAMETERS_VERSION,
                                                 f"{len(missing)} parámetros", check=lambda s, f: auth.check_leader(f)), ok="Parámetros cargados"):
                st.rerun()
    visible = params[~params["clave"].map(text).str.startswith(auth.GOAL_PREFIX)]
    if not visible.empty:
        show_table(visible, ["clave", "valor", "descripcion"])
        with st.expander("Cambiar un valor (precios, porcentajes, metas)"):
            with st.form("edit-param"):
                key = st.selectbox("Parámetro", [text(v) for v in visible["clave"]])
                value = st.text_input("Nuevo valor")
                if st.form_submit_button("Guardar valor"):
                    if not value.strip():
                        st.error("Escribe un valor.")
                    elif attempt(ctx, lambda: write_change(
                            ctx.store, user, "0_Parametros", lambda f: replace_values(f, "clave", key, {"valor": value.strip()[:200]}),
                            "cambiar parámetro", key, f"{key} actualizado", check=lambda s, f: auth.check_leader(f)), ok="Valor actualizado"):
                        st.rerun()
    tab_params.__exit__(None, None, None)
    with tab_goals:
        _goals_admin(ctx)
    tab_diag.__enter__()
    st.write(f"Contrato `{SCHEMA_VERSION}` · rama `{ctx.config.branch}` · archivo `{ctx.config.workbook_path}`")
    st.write("Cifrado de datos confidenciales: " + ("✅ activo" if ctx.config.data_key else "⚠️ desactivado (falta security.data_key)"))
    st.write("Google Workspace: " + ("✅ configurado" if ctx.config.google else "⚠️ desactivado"))
    st.dataframe(pd.DataFrame([{"Hoja": n, "Filas": len(f)} for n, f in data.items()]), hide_index=True)
    for warning in ctx.warnings:
        st.warning(warning)
    theme.section("Respaldo")
    st.caption("El historial de Git NO es un respaldo suficiente. Descarga copias periódicas, guárdalas cifradas y prueba la restauración. "
               "Incluye datos personales; password_hash se exporta en blanco y los datos confidenciales siguen cifrados.")
    if st.button("Preparar copia de respaldo (.xlsx)"):
        if attempt(ctx, lambda: write_audit(ctx.store, user, "7_Log_Trazabilidad", "exportar respaldo", "workbook", "Descarga de respaldo")):
            st.session_state["_backup_bytes"] = serialize_workbook(data)
    if "_backup_bytes" in st.session_state:
        st.download_button("Descargar respaldo", st.session_state["_backup_bytes"], file_name=f"respaldo-sava-{today().isoformat()}.xlsx")
    for level, message in insights.month_alerts(data, parameters, today()):
        st.caption(message)
    st.caption(f"Cierre automático mensual: {'activado' if truthy(parameters.get('cierre.automatico')) else 'desactivado'} "
               "(parámetro cierre.automatico; lo ejecuta GitHub Actions en el repo privado).")
    tab_diag.__exit__(None, None, None)


def _goals_admin(ctx):
    """Metas por persona y mes (plan comercial): el líder fija el objetivo; cada persona reporta su avance."""
    data, user = ctx.data, ctx.user
    users = active_users(data["1_Usuarios"])
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    with st.expander("Definir meta de un periodo"):
        with st.form(form_key("meta")):
            owner = st.selectbox("Persona", list(people), format_func=people.get) if people else None
            period = st.text_input("Periodo (AAAA-MM)", value=today().strftime("%Y-%m"))
            indicator = st.selectbox("Indicador", META_INDICATORS)
            target = st.number_input("Objetivo", min_value=0.0, step=1.0)
            if st.form_submit_button("Guardar meta") and owner:
                meta_id = pending_id("meta", "MET")
                row = {"meta_id": meta_id, "user_id": owner, "periodo": period.strip(), "indicador": indicator,
                       "objetivo": target, "logrado": 0, "actualizado_en": today().isoformat()}
                if attempt(ctx, lambda: write_change(
                        ctx.store, user, "9_Metas", lambda f: append_unique(f, "meta_id", row), "definir meta", meta_id,
                        f"{indicator} {period}", check=lambda s, f: auth.check_leader(f)), clear="meta", ok="Meta guardada"):
                    st.rerun()
    goals = payroll.goal_progress(data, today().strftime("%Y-%m"))
    if goals:
        st.dataframe(pd.DataFrame(goals)[["Persona", "Indicador", "Objetivo", "Logrado", "Avance %"]], hide_index=True)
