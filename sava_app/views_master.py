"""Perfil maestro (solo Líderes): auditoría, equipo, liquidación/cierre mensual y administración."""
from datetime import date

import pandas as pd
import streamlit as st

from sava_app import actions, auth, dialogs, insights, monthly, payroll, personal, rules, tables, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError
from sava_app.data import DataError, append_unique, replace_values, verify_log_chain, write_audit, write_change
from sava_app.schema import (
    SCHEMA_VERSION, META_INDICATORS, serialize_workbook, text, to_number, truthy,
)
from sava_app.ui import active_users, attempt, cop, form_key, kpi_row, pending_id, percentage, person_name, plural, today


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
    st.write(f"{plural(len(log), 'registro')} (se muestran los 500 más recientes).")
    tables.rich_table([
        {"key": "t", "label": "Fecha (COT)", "kind": "muted"}, {"key": "persona", "label": "Persona", "kind": "person"},
        {"key": "modulo", "label": "Módulo", "kind": "pill", "tone": "info"}, {"key": "accion", "label": "Acción", "kind": "strong"},
        {"key": "entidad", "label": "Entidad", "kind": "muted"}, {"key": "detalle", "label": "Detalle", "kind": "text"}],
        [{"t": text(r["timestamp_cot"]).replace("T", " ")[:19], "persona": r["Persona"], "modulo": text(r["modulo"]), "accion": text(r["accion"]),
          "entidad": text(r["entidad_id"]), "detalle": text(r["detalle_cambio"])} for _, r in view.iterrows()], limit=200,
        empty=("No hay registros con esos filtros", ""), icon="security")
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
        top = int(activity["Acciones"].max()) or 1
        tables.rich_table([{"key": "p", "label": "Persona", "kind": "person"}, {"key": "n", "label": "Acciones", "kind": "number"},
                           {"key": "w", "label": "Actividad", "kind": "progress"}],
                          [{"p": r["Persona"], "n": int(r["Acciones"]), "w": round(100 * r["Acciones"] / top)}
                           for _, r in activity.sort_values("Acciones", ascending=False).iterrows()])
    tab_activity.__exit__(None, None, None)
    tab_integrity.__enter__()
    st.markdown("Cada fila de la bitácora guarda el hash de la anterior: si alguien edita o borra filas, la cadena deja de coincidir.")
    if st.button("Verificar cadena de hashes", type="primary"):
        ok, verified, message = verify_log_chain(data)
        (st.success if ok else st.error)(f"{message} Filas verificadas: {verified}.")
    tab_integrity.__exit__(None, None, None)


# --- Equipo --------------------------------------------------------------------------------

def team_view(ctx):
    users = ctx.data["1_Usuarios"]
    if st.button("Agregar persona", type="primary", icon=":material/person_add:", key="tm_new"):
        dialogs.person_dialog(ctx)
    tab_people, tab_manage = st.tabs(["Personas", "Gestionar una persona"])
    with tab_people:
        _people_table(ctx, users)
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


PEOPLE_INLINE = {"Área": "area", "Contrato": "contrato_cps", "Honorarios/mes": "honorarios_mes_cop", "Horas base": "horas_mes_base"}


def _people_table(ctx, users):
    """Tabla del equipo con edición en línea de los datos laborales (solo dirección)."""
    pending = int(users["correo"].map(lambda v: text(v).endswith("@sava.invalid")).sum())
    if pending:
        theme.alert_card("warning", f"{plural(pending, 'persona')} sin correo de Google: no pueden iniciar sesión",
                         "Escríbelo en «Gestionar una persona → Editar datos laborales».")
    if not tables.edit_toggle("tm_edit"):
        def access(r):
            return "Sin acceso" if not truthy(r["activo"]) else ("Correo pendiente" if text(r["correo"]).endswith("@sava.invalid") else "Activo")
        rows = [{"nombre": text(r["nombre_completo"]), "rol": text(r["rol"]), "area": text(r["area"]), "contrato": text(r["contrato_cps"]),
                 "fee": to_number(r["honorarios_mes_cop"]), "horas": to_number(r["horas_mes_base"]), "inicio": text(r["fecha_inicio"]), "acceso": access(r)}
                for _, r in users.iterrows()]
        tables.rich_table([
            {"key": "nombre", "label": "Persona", "kind": "person"}, {"key": "rol", "label": "Rol", "kind": "pill", "tones": {"Lider": "info", "Empleado": "neutral"}},
            {"key": "area", "label": "Área", "kind": "text"}, {"key": "contrato", "label": "Contrato CPS", "kind": "muted"},
            {"key": "fee", "label": "Honorarios/mes", "kind": "money"}, {"key": "inicio", "label": "Inicio", "kind": "date"},
            {"key": "acceso", "label": "Acceso", "kind": "pill", "tones": {"Activo": "success", "Correo pendiente": "warning", "Sin acceso": "neutral"}}], rows)
        st.caption("Activa «Editar en lote» para corregir área, contrato, honorarios u horas base (las horas base solo se ven en ese modo).")
        return
    frame = pd.DataFrame({
        "user_id": users["user_id"].map(text), "Nombre": users["nombre_completo"].map(text), "Rol": users["rol"].map(text),
        "Área": users["area"].map(text), "Contrato": users["contrato_cps"].map(text),
        "Honorarios/mes": users["honorarios_mes_cop"].map(tables.number_or_none), "Horas base": users["horas_mes_base"].map(tables.number_or_none),
        "Inicio": users["fecha_inicio"].map(tables.to_date),
        "Acceso": users.apply(lambda r: "Sin acceso" if not truthy(r["activo"]) else ("Correo pendiente" if text(r["correo"]).endswith("@sava.invalid") else "Activo"), axis=1),
    })
    config = {"user_id": None, "Honorarios/mes": tables.money_column("Honorarios/mes (COP)"), "Inicio": tables.date_column("Inicio"),
              "Horas base": st.column_config.NumberColumn("Horas base", min_value=0.0, max_value=300.0, step=1.0)}
    changes = tables.editable_table(frame, "user_id", list(PEOPLE_INLINE), config, "tm_editor")
    if tables.save_bar(changes):
        mapped = {rid: {PEOPLE_INLINE[c]: v for c, v in cols.items()} for rid, cols in changes.items()}
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "1_Usuarios", "user_id", mapped, lambda sheets, fresh, rid, cols: auth.check_leader(fresh),
                "edición en línea de personas"), ok="Cambios guardados"):
            st.rerun()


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
            confirmed = st.checkbox(f"Confirmo dar de baja a {people[target]}; conservará su historial.", key=f"baja-confirm-{target}")
            if st.button("Dar de baja (sin acceso, conserva su historial)", key=f"baja-{target}", disabled=not confirmed):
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
        total = max(1, int(shown["Total"].max()))
        shown["Peso"] = (100 * shown["Total"] / total).round().astype(int)
        tables.rich_table([
            {"key": "Persona", "label": "Persona", "kind": "person"}, {"key": "Honorarios", "label": "Honorarios", "kind": "money"},
            {"key": "Comisión", "label": "Comisión", "kind": "money"}, {"key": "Bono equipo", "label": "Bono equipo", "kind": "money"},
            {"key": "Horas extra", "label": "Horas extra", "kind": "money"}, {"key": "Total", "label": "Total", "kind": "money"},
            {"key": "Peso", "label": "Frente al mayor pago", "kind": "progress"}], shown.to_dict("records"))
        st.download_button("Descargar liquidación (CSV)", rows.drop(columns="user_id").to_csv(index=False).encode("utf-8"),
                           file_name=f"liquidacion-{period}.csv", mime="text/csv")
    _close_month_box(ctx, period)


def _close_month_box(ctx, period):
    today_ = today()
    theme.section("Cierre mensual asistido", "revisión previa, resumen ejecutivo y cierre")
    if period >= f"{today_.year:04d}-{today_.month:02d}":
        st.caption("Solo se puede cerrar un mes ya terminado.")
        return
    issues = monthly.pre_checks(ctx.data, period)
    blocking = [m for level, m in issues if level == "error"]
    if issues:
        st.markdown("**Revisión previa**")
        for level, message in issues:
            theme.alert_card(level, message)
    else:
        theme.alert_card("success", "Revisión previa sin pendientes: todo listo para cerrar.")
    summary = monthly.executive_summary(ctx.data, period)
    if summary:
        with st.container(border=True):
            st.markdown(summary)
        st.download_button("Descargar resumen (.md)", summary.encode("utf-8"), file_name=f"resumen-{period}.md", mime="text/markdown")
    info = monthly.preview(ctx.data, period)
    if info["filas_a_archivar"]:
        st.write("Se archivarán en `archivo/%s.xlsx`: " % period + ", ".join(f"{n.split('_', 1)[1]}: {c}" for n, c in info["filas_a_archivar"].items()))
    else:
        st.write("No hay filas para archivar; se registrará el resumen y la liquidación.")
    st.caption("Antes de borrar del libro activo, el archivo se sube, se relee y se verifica. Si los datos cambian durante el cierre, se aborta sin borrar nada.")
    sure = st.checkbox("Revisé el resumen y entiendo que el detalle del mes se mueve al archivo", key=f"close-sure-{period}", disabled=bool(blocking))
    if blocking:
        st.caption("Resuelve los errores de la revisión previa para habilitar el cierre.")
    if st.button(f"Cerrar {period}", type="primary", disabled=not sure or bool(blocking), key=f"close-{period}"):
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
    tables.liquidation_table(liq, ctx.data["1_Usuarios"])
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


def _parameter_value(key, value):
    if key.endswith("_cop"):
        return cop(value)
    if key.endswith("_pct"):
        return percentage(value)
    if key == "cierre.automatico":
        return "Activado" if truthy(value) else "Desactivado"
    number = to_number(value)
    if number is not None and key in ("contratista.horas_mes_base", "setup.horas_estimadas"):
        return f"{number:g} h"
    if number is not None and key == "tope.uvt_cantidad":
        return f"{number:,.0f}".replace(",", ".") + " UVT"
    return text(value)


def _parameter_editor(ctx, visible):
    """Edición en línea de parámetros: valores guardados juntos, autorizados contra el libro fresco (solo dirección)."""
    st.caption("Revisa el valor actual con su unidad y escribe el nuevo valor sin símbolo; se guardarán juntos.")
    frame = pd.DataFrame({
        "clave": visible["clave"].map(text),
        "Parámetro": visible["descripcion"].map(text),
        "Valor actual": [_parameter_value(text(row["clave"]), row["valor"]) for _, row in visible.iterrows()],
        "Nuevo valor": visible["valor"].map(text),
    })
    config = {"clave": None, "Parámetro": None, "Valor actual": None,
              "Nuevo valor": st.column_config.TextColumn("Nuevo valor", help="Escribe el número o texto sin formato de moneda ni porcentaje.")}
    changes = tables.editable_table(frame, "clave", ["Nuevo valor"], config, "pm_editor")
    if tables.save_bar(changes):
        mapped = {rid: {"valor": str(cols["Nuevo valor"]).strip()[:200]} for rid, cols in changes.items()}
        if any(not v["valor"] for v in mapped.values()):
            st.error("Un valor no puede quedar vacío.")
        elif attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "0_Parametros", "clave", mapped, lambda sheets, fresh, rid, cols: auth.check_leader(fresh),
                "edición en línea de parámetros"), ok="Parámetros actualizados"):
            st.rerun()

def admin_view(ctx):
    data, user = ctx.data, ctx.user
    tab_params, tab_goals, tab_diag = st.tabs(["Parámetros y precios", "Metas del equipo", "Diagnóstico y respaldo"])
    tab_params.__enter__()
    params = data["0_Parametros"]
    parameters = rules.read_parameters(params)
    missing = rules.missing_parameters(params)
    if missing:
        st.warning(f"Faltan {plural(len(missing), 'parámetro comercial', 'parámetros comerciales')}.")
        if st.button(f"Cargar parámetros base (v{rules.PARAMETERS_VERSION})"):
            def update(frame):
                for key in missing:
                    value, description = rules.PARAMETER_DEFAULTS[key]
                    frame = append_unique(frame, "clave", {"clave": key, "valor": value, "descripcion": description})
                return frame
            if attempt(ctx, lambda: write_change(ctx.store, user, "0_Parametros", update, "cargar parámetros", rules.PARAMETERS_VERSION,
                                                 plural(len(missing), "parámetro"), check=lambda s, f: auth.check_leader(f)), ok="Parámetros cargados"):
                st.rerun()
    visible = params[~params["clave"].map(text).str.startswith(auth.GOAL_PREFIX)]
    if not visible.empty:
        if not tables.edit_toggle("pm_edit"):
            tables.rich_table([{"key": "p", "label": "Parámetro", "kind": "strong"}, {"key": "v", "label": "Valor actual", "kind": "strong"}],
                              [{"p": text(r["descripcion"]) or "Parámetro adicional",
                                "v": _parameter_value(text(r["clave"]), r["valor"])} for _, r in visible.iterrows()])
            st.caption("Activa «Editar en lote» para cambiar precios, porcentajes, horas o metas (se guardan juntos).")
        else:
            _parameter_editor(ctx, visible)
    tab_params.__exit__(None, None, None)
    with tab_goals:
        _goals_admin(ctx)
    tab_diag.__enter__()
    st.write(f"Contrato `{SCHEMA_VERSION}` · rama `{ctx.config.branch}` · archivo `{ctx.config.workbook_path}`")
    st.write("Cifrado de datos confidenciales: " + ("Activo" if ctx.config.data_key else "Desactivado (falta security.data_key)"))
    st.write("Google Workspace: " + ("Configurado" if ctx.config.google else "Desactivado"))
    tables.rich_table([{"key": "h", "label": "Hoja", "kind": "strong"}, {"key": "n", "label": "Filas", "kind": "number"}],
                      [{"h": n, "n": len(f)} for n, f in data.items()])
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
        tables.goal_table(goals)
