"""Catálogo v4.0, caja de ventas (con y sin cliente) y resumen de dinero recibido.

Los valores esperados salen del Plan de Empresa 2026 v4.0, §5.1 y §5.2 (lista desde el 1-dic-2026).
"""
from datetime import date

import pytest

from sava_app import catalog, ledger, payroll, rules, sales_desk
from sava_app.auth import AccessError
from sava_app.data import DataError
from sava_app.schema import ANONYMOUS_SEGMENT, serialize_workbook, text, validate_workbook
from support import FakeGitHub, frame, make_store
from test_payroll import add_payment, add_sale, base_workbook

CEO = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}
VALERIA = {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": "Ventas"}
PARAMS = {k: v for k, (v, _) in rules.PARAMETER_DEFAULTS.items()}
DAY = date(2026, 12, 10)


# --- Catálogo -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("plan", "setup", "start", "monthly", "remaining"), [
    ("basic", False, 440_000, 90_000, 5),               # $350.000 + primer mes de Care
    ("basic", True, 840_000, 90_000, 5),                # + SAVA Setup $400.000
    ("stock_suscripcion", False, 1_040_000, 90_000, 5),
    ("stock_suscripcion", True, 1_440_000, 90_000, 5),
    ("stock_licencia", False, 4_000_000, 0, 0),         # todo incluido: Setup, 12 meses de Care y 2 NFC
])
def test_frequent_combinations_match_plan_section_5_2(plan, setup, start, monthly, remaining):
    q = catalog.quote_plan(PARAMS, plan, with_setup=setup)
    assert (q["pago_inicial_cop"], q["mensualidad_cop"], q["mensualidades_restantes"]) == (start, monthly, remaining)
    assert all(isinstance(line["monto"], int) for line in q["lineas"])


def test_license_never_charges_setup_twice_and_says_what_it_includes():
    q = catalog.quote_plan(PARAMS, "stock_licencia", with_setup=True)
    assert q["valor_unico_cop"] == 4_000_000
    assert [line["concepto"] for line in q["lineas"]] == ["Licencia"]
    assert "12 meses de SAVA Care" in q["notas"][0]


@pytest.mark.parametrize(("quantity", "promo", "total"), [(1, False, 40_000), (2, False, 80_000), (2, True, 70_000), (3, True, 110_000),
                                                         (4, True, 140_000), (1, True, 40_000), (0, True, 0)])
def test_nfc_promotion_applies_to_complete_pairs_only(quantity, promo, total):
    assert catalog.nfc_total(PARAMS, quantity, promo) == total


def test_missing_price_is_reported_not_invented():
    params = dict(PARAMS)
    del params["precio.basic_cop"]
    assert catalog.missing_prices(params) == ["precio.basic_cop"]
    with pytest.raises(ValueError, match="precio.basic_cop"):
        catalog.quote_plan(params, "basic")


def test_allocation_puts_first_care_month_first_then_entry_then_nfc():
    q = catalog.quote_plan(PARAMS, "stock_suscripcion", nfc_quantity=2, nfc_promo=True)
    # primera cuota de la entrada (2 × $475.000) + primer mes de Care
    assert catalog.allocate(q["lineas"], 565_000) == [("SAVA Care", 90_000), ("Entrada suscripción", 475_000)]
    assert catalog.allocate(q["lineas"], q["pago_inicial_cop"]) == [("SAVA Care", 90_000), ("Entrada suscripción", 950_000), ("SAVA NFC", 70_000)]
    assert catalog.allocate(q["lineas"], 0) == []
    # si llega más de lo cotizado, el excedente queda en la entrada, nunca en la mensualidad
    assert catalog.allocate(q["lineas"], 1_200_000) == [("SAVA Care", 90_000), ("Entrada suscripción", 1_040_000), ("SAVA NFC", 70_000)]


def test_price_list_update_detects_and_applies_only_price_keys():
    old = frame("0_Parametros", [{"clave": "precio.care_mensual_cop", "valor": "85000"}, {"clave": "tope.uvt_cantidad", "valor": "3500"}])
    changes = {c["clave"]: (c["actual"], c["nuevo"]) for c in catalog.price_changes(old)}
    assert changes["precio.care_mensual_cop"] == ("85000", "90000")
    assert changes["precio.basic_cop"] == ("", "350000")
    updated = catalog.apply_price_list(old)
    assert catalog.price_changes(updated) == []
    values = dict(zip(updated["clave"].map(text), updated["valor"].map(text)))
    assert values["tope.uvt_cantidad"] == "3500" and list(updated["clave"]).count("precio.care_mensual_cop") == 1


def test_flow_stays_paused_out_of_the_sales_catalog():
    assert all(plan.product != "SAVA Flow" for plan in catalog.PLANS)
    assert all("Flow" not in row["producto"] for row in catalog.price_list_rows(PARAMS))


# --- Caja de ventas -------------------------------------------------------------------------------------------

def _store():
    fake = FakeGitHub(serialize_workbook(base_workbook()))
    return fake, make_store(fake)


def _fields(**extra):
    data = {"venta_id": "VTA-DESK", "pago_id": "PAG-DESK", "plan": "stock_suscripcion", "vendedor_id": "USR-C06",
            "monto_recibido": 1_040_000, "medio": "Nequi", "fecha": DAY, "notas": "soporte 123", "cliente": None}
    data.update(extra)
    return data


def test_sale_without_client_registers_sale_close_and_payments_in_one_commit():
    fake, store = _store()
    puts = fake.puts
    result = sales_desk.register_sale(store, CEO, _fields(descripcion="Venta de mostrador"))
    assert fake.puts == puts + 1
    wb = fake.workbook()
    validate_workbook(wb)
    sale = wb["2_Clientes_Ventas"].iloc[0]
    assert (text(sale["empresa_nombre"]), text(sale["segmento"]), text(sale["etapa_embudo"])) == ("Venta de mostrador", ANONYMOUS_SEGMENT, "5. Cierre")
    assert (text(sale["contacto_nombre"]), text(sale["telefono"]), text(sale["correo_cliente"])) == ("", "", "")
    assert (int(float(sale["valor_unico_cop"])), int(float(sale["monto_recaudado_cop"])), int(float(sale["orden_cierre_mes"]))) == (950_000, 1_040_000, 1)
    payments = wb["8_Pagos"]
    assert sorted(zip(payments["concepto"].map(text), payments["monto_cop"].map(lambda v: int(float(v))))) == \
        [("Entrada suscripción", 950_000), ("SAVA Care", 90_000)]
    assert all(text(n).startswith("[Nequi]") for n in payments["notas"])
    assert result["pendiente_cop"] == 0
    # sin cliente no hay llamada de testimonio, pero sí cuenta para la comisión de quien vendió
    assert not any(text(t).endswith("-CARE7") for t in wb["3_Tareas"]["tarea_id"])
    liq = payroll.liquidate(wb, "2026-12")
    assert {r["user_id"]: r["comision_cop"] for r in liq["filas"]}["USR-C06"] == 104_000  # 10 % de $950.000 + el 1.er mes de SAVA Care ($90.000)


def test_sale_with_client_requires_consent_and_creates_setup_and_follow_up():
    fake, store = _store()
    client = {"empresa_nombre": "Ferretería El Tornillo", "contacto_nombre": "Ana", "telefono": "3000000000", "ciudad": "Tuluá",
              "segmento": "Pyme (<=10 empleados)", "consentimiento": False}
    with pytest.raises(DataError, match="1581"):
        sales_desk.register_sale(store, CEO, _fields(cliente=client))
    sales_desk.register_sale(store, CEO, _fields(cliente=client | {"consentimiento": True}, plan="basic", con_setup=True, monto_recibido=440_000))
    wb = fake.workbook()
    sale = wb["2_Clientes_Ventas"].iloc[0]
    assert (text(sale["producto"]), bool(sale["autorizacion_datos_1581"]), int(float(sale["valor_unico_cop"]))) == ("SAVA Basic", True, 750_000)
    tasks = set(wb["3_Tareas"]["tarea_id"].map(text))
    assert {"TSK-VTA-DESK-SETUP", "TSK-VTA-DESK-CARE7"} <= tasks
    # recibió $440.000 de $840.000: Care primero y el resto a la entrada; quedan $400.000 por cobrar
    assert ledger.receivable(wb) == 400_000


def test_register_sale_is_idempotent_and_leader_only():
    fake, store = _store()
    sales_desk.register_sale(store, CEO, _fields())
    again = sales_desk.register_sale(store, CEO, _fields())
    assert again["repetida"] is True
    assert len(fake.workbook()["8_Pagos"]) == 2
    with pytest.raises(AccessError):
        sales_desk.register_sale(store, VALERIA, _fields(venta_id="VTA-OTRA", pago_id="PAG-OTRA"))


def test_other_income_and_zero_payment_leave_amount_receivable():
    fake, store = _store()
    sales_desk.register_sale(store, CEO, _fields(plan="otro", valor_otro=1_200_000, concepto_otro="Desarrollo a la medida",
                                                 descripcion="Módulo de pedidos", monto_recibido=0))
    wb = fake.workbook()
    assert wb["8_Pagos"].empty
    assert ledger.receivable(wb) == 1_200_000
    with pytest.raises(DataError):
        sales_desk.register_sale(store, CEO, _fields(venta_id="VTA-X", plan="otro", valor_otro=0))


def test_method_note_keeps_only_known_methods():
    assert sales_desk.method_note("Nequi", "cuota 1") == "[Nequi] cuota 1"
    assert sales_desk.method_note("Bitcoin") == "[Otro]"
    assert ledger.payment_method("[Daviplata] x") == "Daviplata"
    assert ledger.payment_method("sin medio") == "Sin dato"


# --- Resumen de dinero ------------------------------------------------------------------------------------------

def test_money_summary_cuts_days_weeks_and_months_in_bogota_dates():
    wb = base_workbook()
    add_sale(wb, "VTA-A", "USR-C06", 1)
    wb["2_Clientes_Ventas"].loc[0, "valor_unico_cop"] = 950_000
    wb["2_Clientes_Ventas"].loc[0, "producto"] = "SAVA Stock (Suscripción)"
    add_payment(wb, "P1", "VTA-A", 475_000, "Entrada suscripción", date="2026-12-10")   # jueves (hoy)
    add_payment(wb, "P2", "VTA-A", 90_000, "SAVA Care", date="2026-12-07")             # lunes de la misma semana
    add_payment(wb, "P3", "VTA-A", 100_000, "SAVA Care", date="2026-11-28")            # mes anterior
    wb["8_Pagos"].loc[0, "notas"] = "[Nequi] cuota 1"
    wb["11_Cierres_Mensuales"] = frame("11_Cierres_Mensuales", [{"periodo": "2026-10", "recaudo_total_cop": 500_000}])
    s = ledger.money_summary(wb, DAY)
    assert (s["hoy"], s["semana"], s["mes"], s["anio"], s["historico"]) == (475_000, 565_000, 565_000, 1_165_000, 1_165_000)
    assert s["por_cobrar"] == 475_000
    assert s["por_medio_mes"] == {"Nequi": 475_000, "Sin dato": 90_000}
    assert s["por_concepto_mes"] == {"Entrada suscripción": 475_000, "SAVA Care": 90_000}
    series = {item["periodo"]: item["monto"] for item in s["serie_mensual"]}
    assert (series["2026-10"], series["2026-11"], series["2026-12"], len(series)) == (500_000, 100_000, 565_000, 12)
    assert all(isinstance(v, int) for v in (s["hoy"], s["mes"], s["anio"], s["por_cobrar"]))


def test_last_periods_crosses_the_year():
    assert ledger.last_periods(date(2026, 2, 3), 4) == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_anonymous_sale_skips_consent_only_without_personal_data():
    base = {"producto": "SAVA NFC", "segmento": ANONYMOUS_SEGMENT, "autorizacion_datos_1581": False, "valor_unico_cop": 40_000}
    assert not any("1581" in m for _, m in rules.sale_issues(base, PARAMS))
    assert any("1581" in m for _, m in rules.sale_issues(base | {"telefono": "300"}, PARAMS))


# --- SAVA NFC en la liquidación y en los cierres del mes -----------------------------------------------------------------

def test_nfc_sale_feeds_half_to_team_bonus_and_does_not_raise_the_month_tier():
    fake, store = _store()
    sales_desk.register_sale(store, CEO, _fields(venta_id="VTA-N1", pago_id="PAG-N1", plan="nfc", nfc_cantidad=2, nfc_promo=True,
                                                 monto_recibido=70_000, descripcion="Etiquetas para feria"))
    wb = fake.workbook()
    sale = wb["2_Clientes_Ventas"].iloc[0]
    assert (text(sale["producto"]), int(float(sale["valor_unico_cop"])), int(float(sale["orden_cierre_mes"]))) == ("SAVA NFC", 70_000, 1)
    assert payroll.month_closes(wb, "2026-12") == 0  # el NFC no es un programa
    liq = payroll.liquidate(wb, "2026-12")
    assert liq["resumen"]["ventas_nfc_cop"] == 70_000
    assert liq["resumen"]["ingreso_care_cop"] == 0             # ya no se confunde con mensualidades
    assert liq["resumen"]["comision_cop"] == 0                  # el NFC no comisiona
    assert liq["resumen"]["bono_equipo_cop"] == 35_000          # 50 % de $70.000, repartido entre el equipo
    # la siguiente venta de un programa sigue siendo la n.º 1 del mes
    sales_desk.register_sale(store, CEO, _fields(venta_id="VTA-P1", pago_id="PAG-P1"))
    program = fake.workbook()["2_Clientes_Ventas"].set_index("venta_id").loc["VTA-P1"]
    assert int(float(program["orden_cierre_mes"])) == 1


def test_team_fee_default_stays_at_130k_by_decision():
    assert rules.PARAMETER_DEFAULTS["contratista.honorarios_mes_cop"][0] == "130000"


def test_theme_never_hides_the_button_that_reopens_the_sidebar():
    """Con el menú lateral cerrado, el botón para abrirlo vive dentro de stToolbar: ocultarlo deja la app sin navegación."""
    import re

    from sava_app.theme import CSS
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)  # sin comentarios
    for rule in re.findall(r"([^{}]+)\{([^}]*)\}", css):
        selectors, body = rule
        if "display:none" in body.replace(" ", ""):
            assert '[data-testid="stToolbar"]' not in [s.strip() for s in selectors.split(",")], selectors
            assert "stExpandSidebarButton" not in selectors
    assert "stExpandSidebarButton" in CSS


# --- SAVA Flow salió del portafolio (Plan de Empresa v5.0, 9-dic-2026) --------------------------------------------

def test_flow_is_not_offered_anymore_but_an_old_payment_still_loads_and_counts():
    from sava_app.schema import PAYMENT_CONCEPTS, SALE_PRODUCTS
    assert "SAVA Flow" not in SALE_PRODUCTS
    assert "Entrada Flow" not in PAYMENT_CONCEPTS
    assert "precio.flow_desde_cop" not in rules.PARAMETER_DEFAULTS
    wb = base_workbook()
    add_sale(wb, "V-OLD", "USR-C02", 1)
    add_payment(wb, "P-OLD", "V-OLD", 800_000, "Entrada Flow")
    validate_workbook(wb)  # un pago histórico no bloquea la app
    assert payroll.liquidate(wb, "2026-12")["resumen"]["comision_cop"] > 0  # ni cambia una liquidación ya hecha
