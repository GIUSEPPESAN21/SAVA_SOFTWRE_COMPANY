"""Perfil maestro (solo Líderes): auditoría, equipo, liquidación/cierre mensual y administración."""
from datetime import date

import pandas as pd
import streamlit as st

from sava_app import actions, auth, catalog, dialogs, editors, insights, monthly, payroll, personal, rules, tables, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError, UnreadableError, generate_key
from sava_app.data import append_unique, upsert_row, verify_log_chain, write_audit, write_change
from sava_app.schema import (
    SCHEMA_VERSION, META_INDICATORS, serialize_workbook, shown, text, to_number, truthy,
)
from sava_app.ui import active_users, attempt, cop, form_key, kpi_row, page_actions, pending_id, person_name, today, view_switch


NO_PERSON = "—"  # acciones del sistema o de una cuenta que ya no existe


# --- Auditoría ----------------------------------------------------------------------------

def audit_view(ctx):
    data, users = ctx.data, ctx.data["1_Usuarios"]
    log = data["7_Log_Trazabilidad"].copy()
    st.caption("Registro de todo lo que hace cada persona. Cada fila queda encadenada con un hash: editar o borrar filas se DETECTA "
               "(no se impide: quien tenga permiso de escritura en el repositorio privado podría recalcular la cadena).")
    names = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    view_aud_view = view_switch(["Bitácora", "Actividad por persona", "Integridad"], "aud_view")
    if view_aud_view == "Bitácora":
        left, middle, right = st.columns(3)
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
        view["Persona"] = view["usuario_id"].map(lambda v: names.get(text(v), NO_PERSON))
        st.write(f"{len(log)} registros (se muestran los 500 más recientes).")
        tables.rich_table([
            {"key": "t", "label": "Fecha (COT)", "kind": "muted"}, {"key": "persona", "label": "Persona", "kind": "person"},
            {"key": "modulo", "label": "Módulo", "kind": "pill", "tone": "info"}, {"key": "accion", "label": "Acción", "kind": "strong"},
            {"key": "entidad", "label": "Entidad", "kind": "muted"}, {"key": "detalle", "label": "Detalle", "kind": "text"}],
            [{"t": text(r["timestamp_cot"]).replace("T", " ")[:19], "persona": r["Persona"], "modulo": text(r["modulo"]), "accion": text(r["accion"]),
              "entidad": text(r["entidad_id"]), "detalle": text(r["detalle_cambio"])} for _, r in view.iterrows()], limit=200,
            empty=("No hay registros con esos filtros", ""), icon="🛡️")
        st.download_button("Descargar bitácora filtrada (CSV)", log.drop(columns="_t").to_csv(index=False).encode("utf-8"),
                           file_name=f"bitacora-sava-{today().isoformat()}.csv", mime="text/csv")
    if view_aud_view == "Actividad por persona":
        theme.section("Últimos 30 días")
        recent = data["7_Log_Trazabilidad"]
        cutoff = (today().toordinal() - 30)
        recent = recent[recent["timestamp_cot"].map(lambda v: bool(text(v)) and date.fromisoformat(text(v)[:10]).toordinal() >= cutoff).astype(bool)]
        if recent.empty:
            st.caption("Sin actividad reciente.")
        else:
            recent = recent[recent["usuario_id"].map(text).isin(set(names))]  # solo personas que siguen en el programa
            activity = recent.groupby("usuario_id").size().rename("Acciones").reset_index()
            activity["Persona"] = activity["usuario_id"].map(lambda v: names.get(text(v), NO_PERSON))
            top = int(activity["Acciones"].max()) if len(activity) else 1
            tables.rich_table([{"key": "p", "label": "Persona", "kind": "person"}, {"key": "n", "label": "Acciones", "kind": "number"},
                               {"key": "w", "label": "Actividad", "kind": "progress"}],
                              [{"p": r["Persona"], "n": int(r["Acciones"]), "w": round(100 * r["Acciones"] / top)}
                               for _, r in activity.sort_values("Acciones", ascending=False).iterrows()])
    if view_aud_view == "Integridad":
        st.markdown("Cada fila de la bitácora guarda el hash de la anterior: si alguien edita o borra filas, la cadena deja de coincidir.")
        if st.button("Verificar cadena de hashes", type="primary"):
            ok, verified, message = verify_log_chain(data)
            (st.success if ok else st.error)(f"{message} Filas verificadas: {verified}.")


# --- Equipo --------------------------------------------------------------------------------

def team_view(ctx):
    users = ctx.data["1_Usuarios"]
    if page_actions(ctx, [(":material/person_add: Agregar persona", "tm_new", "primary")])[0]:
        dialogs.person_dialog(ctx)
    _people(ctx, users)
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    if not people:
        return
    theme.section("Datos confidenciales y salida del equipo")
    target = st.selectbox("Persona", list(people), format_func=people.get, key="manage-target")
    row = users[users["user_id"].map(text) == target].iloc[0]
    _confidential(ctx, target, people[target])
    _offboarding(ctx, target, people, row)


def _people(ctx, users):
    """El equipo en una sola lista; acceso, contrato y pago se editan en la misma ventana."""
    pending = int(users["correo"].map(lambda v: text(v).endswith("@sava.invalid")).sum())
    if pending:
        theme.alert_card("warning", f"{pending} {'persona sin correo' if pending == 1 else 'personas sin correo'} de Google: no pueden iniciar sesión",
                         "Escribe su correo de acceso con el botón de editar.")

    def access(r):
        return "Sin acceso" if not truthy(r["activo"]) else ("Correo pendiente" if text(r["correo"]).endswith("@sava.invalid") else "Activo")

    rows = [{"id": text(r["user_id"]), "nombre": text(r["nombre_completo"]), "rol": text(r["rol"]), "area": text(r["area"]),
             "contrato": text(r["contrato_cps"]), "fee": to_number(r["honorarios_mes_cop"]), "horas": to_number(r["horas_mes_base"]),
             "inicio": text(r["fecha_inicio"])[:10], "acceso": access(r), "correo": "" if text(r["correo"]).endswith("@sava.invalid") else text(r["correo"])}
            for _, r in users.iterrows()]
    columns = [{"key": "nombre", "label": "Persona", "kind": "person", "w": 2.6},
               {"key": "area", "label": "Área", "w": 2.2, "edit": "text", "max_chars": 80},
               {"key": "fee", "label": "Honorarios/mes", "form_label": "Honorarios al mes (COP)", "kind": "money", "w": 1.5, "edit": "money"},
               {"key": "acceso", "label": "Acceso", "kind": "pill", "tones": {"Activo": "success", "Correo pendiente": "warning", "Sin acceso": "neutral"}, "w": 1.4},
               {"key": "correo", "label": "Correo de Google para entrar", "edit": "text", "max_chars": 120, "placeholder": "correo@gmail.com", "hidden": True},
               {"key": "contrato", "label": "Contrato CPS", "edit": "text", "max_chars": 40, "hidden": True},
               {"key": "horas", "label": "Horas base al mes", "edit": "number", "step": 1, "max": 300, "hidden": True},
               {"key": "inicio", "label": "Fecha de inicio", "edit": "date", "hidden": True}]
    changes = tables.data_list(rows, columns, "tm", title_key="nombre")
    if changes:
        fields = {"area": "area", "contrato": "contrato_cps", "fee": "honorarios_mes_cop", "horas": "horas_mes_base", "correo": "correo", "inicio": "fecha_inicio"}
        mapped = {rid: {fields[c]: (text(value).lower() if c == "correo" else value) for c, value in cols.items()} for rid, cols in changes.items()}
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "1_Usuarios", "user_id", mapped, lambda sheets, fresh, rid, cols: auth.check_edit_person(sheets, fresh, rid, cols),
                "editar persona"), ok="Guardado"):
            st.rerun()


def replace_unreadable_ok(unreadable, values, key):
    """Dentro del formulario: una ficha que no abre solo se reemplaza con confirmación y con algún dato escrito.

    Devuelve el motivo por el que no se puede guardar, o "" si se puede. El aviso va antes de los campos.
    """
    if not unreadable:
        return ""
    sure = st.checkbox("Entiendo que esto reemplaza la ficha anterior", key=f"{key}-reemplazar")
    if not any(value.strip() for value in values.values()):
        return "Escribe al menos un dato para reemplazar la ficha."
    return "" if sure else "Marca la casilla para reemplazar la ficha anterior."


UNREADABLE_NOTE = ("Esta ficha se guardó con otra clave de cifrado y no se puede abrir. Si tienes la clave anterior, agrégala en "
                   "Secrets en `security.previous_data_keys`. Si se perdió, escribe los datos de nuevo.")


def _new_key(target):
    """Crea una clave al azar para pegarla en Secrets. No se guarda ni se registra: desaparece con la próxima acción."""
    if not st.button("Crear una clave", key=f"conf-newkey-{target}"):
        return
    st.code(f'[security]\ndata_key = "{generate_key()}"', language="toml")
    st.caption("Copia las dos líneas al final de Secrets, en los ajustes de la app en Streamlit, y guarda. Si ya hay un título "
               "[security], reemplaza el que está. Guarda también una copia fuera de la nube: sin ella no se recuperan los datos. "
               "No la envíes por chat. Cada vez que tocas el botón sale una clave distinta.")


def _confidential(ctx, target, name):
    key = ctx.config.data_key
    with st.expander("Datos confidenciales (cifrados)"):
        if not key:
            st.warning("Falta security.data_key en Secrets: sin clave no se guardan ni se muestran datos confidenciales.")
            _new_key(target)
            return
        st.caption("Se guardan cifrados (Fernet). Cada consulta de un líder queda en la bitácora. El historial de Git conserva versiones previas cifradas.")
        state_key, lost_key = f"_conf_{target}", f"_conf_lost_{target}"
        if st.button("Ver / editar datos", key=f"conf-open-{target}"):
            st.session_state.pop(lost_key, None)
            try:
                st.session_state[state_key] = personal.read_personal(ctx.data, key, ctx.config.previous_keys, target, ctx.user)
                attempt(ctx, lambda: personal.log_personal_view(ctx.store, ctx.user, target), quiet=True)
            except UnreadableError:
                st.session_state[state_key], st.session_state[lost_key] = {}, True
            except (CryptoError, auth.AccessError) as exc:
                st.error(str(exc))
        if state_key not in st.session_state:
            return
        current, unreadable = st.session_state[state_key], st.session_state.get(lost_key, False)
        if unreadable:
            st.warning(UNREADABLE_NOTE)
        with st.form(f"conf-form-{target}"):
            values = {k: st.text_input(label, value=current.get(k, ""), key=f"conf-{target}-{k}") for k, label in PERSONAL_FIELDS}
            blocked = replace_unreadable_ok(unreadable, values, f"conf-{target}")
            if st.form_submit_button("Guardar (cifrado)"):
                if blocked:
                    st.error(blocked)
                elif attempt(ctx, lambda: personal.save_personal(ctx.store, ctx.user, key, target, values), ok=f"Datos de {name} guardados"):
                    st.session_state[state_key] = values
                    if st.session_state.pop(lost_key, None):
                        st.rerun()


def _offboarding(ctx, target, people, row):
    user, users = ctx.user, ctx.data["1_Usuarios"]
    if target == user["id"]:
        st.caption("No puedes quitar tu propia cuenta.")
        return
    name = people[target]
    others = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in active_users(users).iterrows() if text(r["user_id"]) != target}
    with st.expander("Quitar del equipo", icon=":material/person_remove:"):
        pending = personal.open_work_count(ctx.data, target)
        heir = ""
        if pending:
            heir = st.selectbox(f"Tiene {pending} {'pendiente' if pending == 1 else 'pendientes'} (tareas, clientes o reuniones). ¿Quién los recibe?", list(others),
                                format_func=others.get, index=list(others).index(user["id"]) if user["id"] in others else 0, key=f"reassign-{target}")
        left, right = st.columns(2, gap="large")
        with left:
            st.markdown("**Solo quitarle el acceso**")
            st.caption("Sigue en el programa, pero no puede entrar. Se puede devolver.")
            if truthy(row["activo"]):
                if st.button("Quitar acceso", key=f"baja-{target}", use_container_width=True):
                    if attempt(ctx, lambda: personal.deactivate_user(ctx.store, user, target, heir), ok="Ya no tiene acceso"):
                        st.rerun()
            elif st.button("Devolver acceso", key=f"react-{target}", use_container_width=True):
                if attempt(ctx, lambda: personal.reactivate_user(ctx.store, user, target), ok="Acceso devuelto"):
                    st.rerun()
        with right:
            st.markdown("**Eliminar de todo el programa**")
            st.caption("Borra su cuenta, metas, datos confidenciales e historial de liquidaciones. Lo que ya terminó queda a tu nombre, así los totales no cambian.")
            paid = ctx.data["12_Liquidaciones"]
            paid = paid[paid["user_id"].map(text) == target]
            if len(paid):
                st.download_button("Descargar sus liquidaciones (CSV)", paid.to_csv(index=False).encode("utf-8"), file_name=f"liquidaciones-{target}.csv",
                                   mime="text/csv", key=f"paid-{target}")
            sure = st.checkbox(f"Sí, eliminar a {name}. No se puede deshacer.", key=f"erase-confirm-{target}")
            if st.button("Eliminar", key=f"erase-{target}", type="primary", disabled=not sure, use_container_width=True):
                if attempt(ctx, lambda: personal.erase_user(ctx.store, user, target, heir), ok="Persona eliminada"):
                    st.session_state.pop("manage-target", None)
                    st.rerun()
        st.caption("La auditoría conserva solo el código de la persona y el repositorio privado guarda versiones anteriores del archivo.")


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
        st.caption("Ajustes → Parámetros → «Cargar parámetros base».")
        return
    s = result["resumen"]
    kpi_row([("Recibido en el mes", cop(s["recaudo_total_cop"]), None), ("Pago al equipo", cop(s["equipo_cop"]), None),
             ("Reserva de nómina", cop(s["reserva_cop"]), None), ("SAVA (25 %)", cop(s["sava_cop"]), None)])
    kpi_row([("Honorarios", cop(s["honorarios_cop"]), None), ("Comisiones (10 %)", cop(s["comision_cop"]), None),
             ("Bono de equipo (5 % c/u + NFC)", cop(s["bono_equipo_cop"]), None), ("Joseph (75 %)", cop(s["joseph_cop"]), None)])
    st.caption(f"SAVA Care del mes: {cop(s['ingreso_care_cop'])} (solo el primer mes, cobrado con la venta, comisiona). "
               "Reparto: primero el equipo, luego la reserva de un mes de honorarios y del resto 25 % SAVA y 75 % Joseph.")
    if s.get("anticipo_cop"):
        st.info(f"Honorarios del mes ya pagados por Joseph de su bolsillo: {cop(s['anticipo_cop'])}. A cada contratista solo le falta "
                f"comisión, bono y horas extra. Con lo recibido Joseph recupera {cop(s['recuperado_cop'])}"
                + (f"; faltan {cop(s['por_recuperar_cop'])}." if s["por_recuperar_cop"] else ", todo lo que pagó."), icon=":material/savings:")
    elif s["falta_cop"]:
        st.warning(f"Lo recibido aún no alcanza para pagar al equipo: faltan {cop(s['falta_cop'])}. Si el mes cierra así, se cubre con la reserva de nómina o con aporte de Joseph.")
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


PARAM_GROUPS = (("money", "Precios", "pesos colombianos"), ("pct", "Comisiones y reparto", "porcentajes"), ("text", "Otros parámetros", ""))


def _param_kind(key):
    return "money" if key.endswith("_cop") else "pct" if key.endswith("_pct") else "text"


def _param_text(key, value):
    """Valor tal como se guarda en la hoja: números enteros sin «.0»; el texto, sin espacios sobrantes."""
    if _param_kind(key) != "text" and value not in (None, ""):
        try:
            number = float(value)
            return str(int(number)) if number.is_integer() else f"{number:g}"
        except (TypeError, ValueError):
            pass
    return "" if value is None else str(value).strip()[:200]


def _parameter_editor(ctx, visible):
    """Parámetros agrupados, con edición en una ventana; precios con «$» y porcentajes con «%» (se guardan sin formato)."""
    keys = visible["clave"].map(text)
    changes = {}
    for kind, title, note in PARAM_GROUPS:
        part = visible[keys.map(_param_kind) == kind]
        if part.empty:
            continue
        theme.section(title, note)
        rows = [{"id": text(r["clave"]), "p": (text(r["descripcion"]) or text(r["clave"])).rstrip("."), "v": text(r["valor"]), "k": text(r["clave"])}
                for _, r in part.iterrows()]
        columns = [{"key": "p", "label": "Parámetro", "kind": "strong", "w": 4},
                   {"key": "v", "label": "Valor", "w": 1.4, "kind": "money" if kind == "money" else "number" if kind == "pct" else "text",
                    "suffix": " %", "edit": {"money": "money", "pct": "pct"}.get(kind, "text")}]
        changes.update(tables.data_list(rows, columns, f"pm_{kind}", page_size=50, title_key="p"))
    if changes:
        mapped = {rid: {"valor": _param_text(rid, cols["v"])} for rid, cols in changes.items()}
        if any(not value["valor"] for value in mapped.values()):
            st.error("Un valor no puede quedar vacío.")
        elif attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "0_Parametros", "clave", mapped, lambda sheets, fresh, rid, cols: auth.check_leader(fresh),
                "edición en línea de parámetros"), ok="Parámetro actualizado"):
            st.rerun()


def _price_list_update(ctx, params):
    """Compara los precios guardados con la lista oficial vigente y los actualiza con un clic (queda en la auditoría)."""
    changes = catalog.price_changes(params)
    if not changes:
        st.success(f"Precios al día: {catalog.PRICE_VERSION}.", icon=":material/verified:")
        return
    with st.container(border=True):
        st.warning(f"{len(changes)} precios no coinciden con la lista oficial ({catalog.PRICE_VERSION}).")
        tables.rich_table([{"key": "descripcion", "label": "Precio", "kind": "strong"}, {"key": "actual", "label": "Hoy"},
                           {"key": "nuevo", "label": "Lista oficial"}], [c | {"actual": c["actual"] or "falta"} for c in changes])
        if st.button("Actualizar lista de precios", type="primary", key="adm_prices", icon=":material/sell:"):
            if attempt(ctx, lambda: write_change(ctx.store, ctx.user, "0_Parametros", catalog.apply_price_list, "actualizar lista de precios",
                                                 "precios", f"{catalog.PRICE_VERSION}: " + ", ".join(c["clave"] for c in changes),
                                                 check=lambda s, f: auth.check_leader(f)), ok="Lista de precios actualizada"):
                st.rerun()


def _current_parameters_update(ctx, params):
    """Esquema de pagos vigente (otrosí N.º 2): comisión 10 %, bono 5 % por contratista, reparto 25/75 y honorarios."""
    changes = rules.parameter_changes(params)
    if not changes:
        st.caption(":material/check_circle: Comisiones, honorarios y reparto al día con el Plan de Empresa y el otrosí N.º 2.")
        return
    with st.container(border=True):
        st.markdown(f"**Esquema de pagos vigente** · {len(changes)} {'cambio' if len(changes) == 1 else 'cambios'} por aplicar")
        tables.rich_table([{"key": "clave", "label": "Parámetro", "kind": "strong"}, {"key": "actual", "label": "Hoy"}, {"key": "nuevo", "label": "Nuevo"}],
                          [c | {"nuevo": c["nuevo"] or "se retira"} for c in changes])
        if st.button("Aplicar parámetros vigentes", type="primary", key="adm_current_params", icon=":material/payments:"):
            if attempt(ctx, lambda: write_change(ctx.store, ctx.user, "0_Parametros", rules.apply_current_parameters, "aplicar parámetros vigentes",
                                                 "parametros", ", ".join(c["clave"] for c in changes),
                                                 check=lambda s, f: auth.check_leader(f)), ok="Parámetros actualizados"):
                st.rerun()


def admin_view(ctx):
    data, user = ctx.data, ctx.user
    params = data["0_Parametros"]
    parameters = rules.read_parameters(params)  # lo usan «Parámetros y precios» y «Diagnóstico y respaldo»
    view_adm_view = view_switch(["Parámetros y precios", "Metas del equipo", "Diagnóstico y respaldo", "Auditoría"], "adm_view")
    if view_adm_view == "Parámetros y precios":
        missing = rules.missing_parameters(params)
        if missing:
            st.warning(f"Faltan {len(missing)} parámetros comerciales.")
            if st.button("Cargar parámetros base"):
                def update(frame):
                    for key in missing:
                        value, description = rules.PARAMETER_DEFAULTS[key]
                        frame = append_unique(frame, "clave", {"clave": key, "valor": value, "descripcion": description})
                    return frame
                if attempt(ctx, lambda: write_change(ctx.store, user, "0_Parametros", update, "cargar parámetros", rules.PARAMETERS_VERSION,
                                                     f"{len(missing)} parámetros", check=lambda s, f: auth.check_leader(f)), ok="Parámetros cargados"):
                    st.rerun()
        _price_list_update(ctx, params)
        _current_parameters_update(ctx, params)
        visible = params[~params["clave"].map(text).str.startswith(auth.GOAL_PREFIX)]
        if not visible.empty:
            _parameter_editor(ctx, visible)
    if view_adm_view == "Metas del equipo":
        _goals_admin(ctx)
    if view_adm_view == "Diagnóstico y respaldo":
        st.write(f"Contrato `{SCHEMA_VERSION}` · rama `{ctx.config.branch}` · archivo `{ctx.config.workbook_path}`")
        st.write("Cifrado de datos confidenciales: " + (":material/check_circle: activo" if ctx.config.data_key else ":material/warning: desactivado (falta security.data_key)"))
        st.write("Google Workspace: " + (":material/check_circle: configurado" if ctx.config.google else ":material/warning: desactivado"))
        tables.rich_table([{"key": "h", "label": "Hoja", "kind": "strong"}, {"key": "n", "label": "Filas", "kind": "number"}],
                          [{"h": n, "n": len(f)} for n, f in data.items()])
        for warning in ctx.warnings:
            st.warning(warning)
        theme.section("Respaldo")
        st.caption("El historial de Git NO es un respaldo suficiente. Descarga copias periódicas, guárdalas cifradas y prueba la restauración. "
                   "Incluye datos personales; password_hash se exporta en blanco y los datos confidenciales siguen cifrados.")
        if st.button("Preparar copia de respaldo (.xlsx)"):
            if attempt(ctx, lambda: write_audit(ctx.store, user, "7_Log_Trazabilidad", "exportar respaldo", "workbook", "Descarga de respaldo"), quiet=True):
                st.session_state["_backup_bytes"] = serialize_workbook(data)
        if "_backup_bytes" in st.session_state:
            st.download_button("Descargar respaldo", st.session_state["_backup_bytes"], file_name=f"respaldo-sava-{today().isoformat()}.xlsx")
        for _level, message in insights.month_alerts(data, parameters, today()):
            st.caption(message)
        st.caption(f"Cierre automático mensual: {'activado' if truthy(parameters.get('cierre.automatico')) else 'desactivado'} "
                   "(parámetro cierre.automatico; lo ejecuta GitHub Actions en el repo privado).")
    if view_adm_view == "Auditoría":
        audit_view(ctx)


def _goals_admin(ctx):
    """Metas por persona y mes (plan comercial): el líder fija el objetivo; cada persona reporta su avance."""
    data, user = ctx.data, ctx.user
    users = active_users(data["1_Usuarios"])
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    with st.expander("Definir meta de un periodo"):
        with st.form(form_key("meta")):
            owner = st.selectbox("Persona", list(people), format_func=people.get) if people else None
            period = st.text_input("Periodo (AAAA-MM)", value=today().strftime("%Y-%m"))
            indicator = st.selectbox("Indicador", META_INDICATORS, format_func=shown)
            target = st.number_input("Objetivo", min_value=0.0, step=1.0)
            if st.form_submit_button("Guardar meta") and owner:
                meta_id = pending_id("meta", "MET")
                row = {"meta_id": meta_id, "user_id": owner, "periodo": period.strip(), "indicador": indicator,
                       "objetivo": target, "logrado": 0, "actualizado_en": today().isoformat()}
                if attempt(ctx, lambda: write_change(
                        ctx.store, user, "9_Metas", lambda f: append_unique(f, "meta_id", row), "definir meta", meta_id,
                        f"{indicator} {period}", check=lambda s, f: auth.check_leader(f)), clear="meta", ok="Meta guardada"):
                    st.rerun()
    _goal_start(ctx)
    goals = payroll.goal_progress(data, today().strftime("%Y-%m"), today=today())
    strip = tables.goal_status_html(goals)
    if strip:
        st.markdown(strip, unsafe_allow_html=True)
    editors.goals_editor(ctx, goals, "goals_admin")


def _goal_start(ctx):
    """Día en que arrancan las metas del mes (el ritmo se mide desde ahí). Se guarda en 0_Parametros por mes."""
    period = today().strftime("%Y-%m")
    key = payroll.goal_start_key(period)
    current = int(to_number(rules.read_parameters(ctx.data["0_Parametros"]).get(key)) or 1)
    with st.expander(f"Ritmo de las metas: este mes se mide desde el día {current}"):
        st.caption("Si el plan del mes empezó después del día 1 (por ejemplo, del 10 al 31), pon aquí ese día para que el "
                   "ritmo esperado no marque atrasos que no existen. Cuentan los días hábiles (lunes a viernes, sin festivos fijos).")
        with st.form(form_key("goal_start")):
            day = st.number_input("Las metas de este mes arrancan el día", min_value=1, max_value=31, value=current, step=1)
            if st.form_submit_button("Guardar día de inicio"):
                row = {"clave": key, "valor": str(int(day)), "descripcion": f"Día en que arrancan las metas de {period} (ritmo)"}
                if attempt(ctx, lambda: write_change(
                        ctx.store, ctx.user, "0_Parametros", lambda f: upsert_row(f, "clave", key, row), "ajustar inicio de metas", key,
                        f"desde el día {int(day)}", check=lambda s, f: auth.check_leader(f)), clear="goal_start", ok="Día de inicio guardado"):
                    st.rerun()
