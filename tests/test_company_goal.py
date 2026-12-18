"""Meta de la empresa para marcar: saldo del mes con el esquema 10 % + 5 % por contratista y NFC 50 %."""
import json

import pytest

from sava_app import company_goal as cg
from sava_app.catalog import PRICE_LIST_V4

PARAMS = {key: value for key, (value, _desc) in PRICE_LIST_V4.items()}
TEAM = ["U-ALE", "U-SAL"]


def december(done=True):
    plan = cg.default_plan("2026-12", TEAM, 130000)
    for item in plan["items"]:
        item["hecho"] = done
    return plan


def test_december_plan_is_two_basic_and_nine_nfc():
    plan = cg.default_plan("2026-12", TEAM, 130000)
    products = [item["producto"] for item in plan["items"]]
    assert products.count("basic") == 2 and products.count("nfc_par") == 2 and products.count("nfc") == 5
    assert plan["honorarios_cop"] == 170000
    assert [i["vendedor_id"] for i in plan["items"] if i["producto"] == "basic"] == TEAM
    assert cg.default_plan("2027-01", TEAM, 130000) == {"honorarios_cop": 130000, "items": []}


def test_full_december_goal_matches_financial_model():
    # 2 × (350.000 + 90.000) + 2 × 70.000 + 5 × 40.000 = 1.220.000
    result = cg.balance(december(), PARAMS, TEAM)
    assert result["ingreso_cop"] == 1220000
    # cada uno: 170.000 + 44.000 (10 % de su Basic) + 44.000 (5 % de 2 Basic) + 85.000 (mitad de 170.000 de NFC)
    for uid in TEAM:
        assert result["personas"][uid] == {"honorarios_cop": 170000, "comision_cop": 44000, "bono_cop": 129000, "total_cop": 343000}
    assert result["equipo_cop"] == 686000
    assert result["utilidad_cop"] == 534000
    assert result["reserva_cop"] == 340000
    assert result["sava_cop"] == 48500 and result["joseph_cop"] == 145500
    assert result["falta_honorarios_cop"] == 0


def test_nothing_sold_shows_shortfall_for_fees():
    result = cg.balance(december(done=False), PARAMS, TEAM)
    assert result["ingreso_cop"] == 0 and result["equipo_cop"] == 340000
    assert result["falta_honorarios_cop"] == 340000 and result["reserva_cop"] == 0
    assert result["sava_cop"] == 0 and result["joseph_cop"] == 0


def test_sale_by_joseph_pays_bonus_but_no_commission():
    plan = {"honorarios_cop": 130000, "items": [{"id": "1", "producto": "suscripcion", "vendedor_id": "U-JOSEPH", "hecho": True}]}
    result = cg.balance(plan, PARAMS, TEAM)
    assert result["ingreso_cop"] == 1040000  # 950.000 + 90.000
    for uid in TEAM:
        assert result["personas"][uid]["comision_cop"] == 0
        assert result["personas"][uid]["bono_cop"] == 52000  # 5 % de 1.040.000


def test_only_done_false_projects_the_whole_goal():
    plan = december(done=False)
    assert cg.balance(plan, PARAMS, TEAM, only_done=False)["ingreso_cop"] == 1220000


def test_progress_and_set_done():
    plan = cg.set_done(december(done=False), "1", True)
    assert cg.progress(plan, PARAMS) == {"hechas": 1, "total": 9, "ingreso_cop": 440000, "meta_cop": 1220000, "pct": 36}
    with pytest.raises(cg.GoalError):
        cg.set_done(plan, "99", True)


def test_rates_come_from_parameters():
    params = dict(PARAMS, **{"comision.vendedor_pct": "20"})
    plan = {"honorarios_cop": 0, "items": [{"id": "1", "producto": "basic", "vendedor_id": "U-ALE", "hecho": True}]}
    assert cg.balance(plan, params, TEAM)["personas"]["U-ALE"]["comision_cop"] == 88000


def test_odd_nfc_bonus_split_keeps_every_peso():
    params = dict(PARAMS, **{"precio.nfc_cop": "40001"})
    plan = {"honorarios_cop": 0, "items": [{"id": "1", "producto": "nfc", "hecho": True}]}
    people = cg.balance(plan, params, TEAM)["personas"]
    assert people["U-ALE"]["bono_cop"] + people["U-SAL"]["bono_cop"] == 20000  # 50 % de 40.001, entero


def test_full_reserve_sends_everything_to_the_split():
    params = dict(PARAMS, **{"reserva.saldo_cop": "340000"})
    result = cg.balance(december(), params, TEAM)
    assert result["reserva_cop"] == 0
    assert (result["sava_cop"], result["joseph_cop"]) == (133500, 400500)  # 534.000 × 25 % y 75 %


def test_round_trip_and_validation():
    plan = december(done=False)
    stored = {cg.plan_key("2026-12"): cg.dump_plan(plan)}
    assert cg.read_plan(stored, "2026-12") == plan
    assert cg.read_plan({}, "2026-12") is None
    with pytest.raises(cg.GoalError):
        cg.normalize({"honorarios_cop": 1, "items": [{"producto": "otro"}]})
    with pytest.raises(cg.GoalError):
        cg.read_plan({cg.plan_key("2026-12"): "{roto"}, "2026-12")
    with pytest.raises(cg.GoalError):
        cg.unit_price({}, "basic")
    assert json.loads(cg.dump_plan(plan))["honorarios_cop"] == 170000


def test_apply_current_parameters_retires_old_scheme_and_keeps_operational_values():
    import pandas as pd

    from sava_app import rules
    old = pd.DataFrame([
        {"clave": "comision.cerrador_3_mas_pct", "valor": "13", "descripcion": ""},
        {"clave": "reparto.ceo_pct", "valor": "60", "descripcion": ""},
        {"clave": "precio.flow_desde_cop", "valor": "600000", "descripcion": ""},
        {"clave": "precio.care_mensual_cop", "valor": "85000", "descripcion": ""},
        {"clave": "reserva.saldo_cop", "valor": "340000", "descripcion": ""},
        {"clave": "empresa.correo", "valor": "x@example.test", "descripcion": ""},
    ])
    changes = {c["clave"]: c["nuevo"] for c in rules.parameter_changes(old)}
    assert changes["precio.care_mensual_cop"] == "90000" and changes["reparto.ceo_pct"] == ""
    assert "reserva.saldo_cop" not in changes  # lo lleva la operación: no se pisa
    new = rules.read_parameters(rules.apply_current_parameters(old))
    assert new["comision.vendedor_pct"] == "10" and new["reparto.sava_pct"] == "25" and new["precio.care_mensual_cop"] == "90000"
    assert new["reserva.saldo_cop"] == "340000" and new["empresa.correo"] == "x@example.test"
    assert not set(rules.RETIRED_PARAMETERS) & set(new)
    assert rules.parameter_changes(rules.apply_current_parameters(old)) == []  # idempotente


def test_advance_paid_by_joseph_is_recovered_with_each_sale():
    # Joseph pagó de su bolsillo los honorarios de diciembre: 2 × 170.000 = 340.000.
    nothing = cg.balance(december(done=False), PARAMS, TEAM, advance=340000)
    assert (nothing["anticipo_cop"], nothing["recuperado_cop"], nothing["por_recuperar_cop"]) == (340000, 0, 340000)
    plan = december(done=False)
    plan["items"][0]["hecho"] = True  # un SAVA Basic: 440.000
    one = cg.balance(plan, PARAMS, TEAM, advance=340000)
    # lo recibido paga primero comisión y bonos: 44.000 + 2 × 22.000 = 88.000; el resto devuelve el anticipo
    assert one["recuperado_cop"] == 340000 and one["por_recuperar_cop"] == 0
    nfc_only = december(done=False)
    nfc_only["items"][2]["hecho"] = True  # un par NFC: 70.000, 35.000 de bono
    assert cg.balance(nfc_only, PARAMS, TEAM, advance=340000)["recuperado_cop"] == 35000
    assert cg.balance(december(), PARAMS, TEAM)["anticipo_cop"] == 0


def test_goal_items_follow_prospects_closed_in_the_pipeline():
    import pandas as pd
    plan = december(done=False)
    plan["items"][0]["venta_id"] = "VTA-1"
    plan["items"][1]["venta_id"] = "VTA-2"
    sales = pd.DataFrame([{"venta_id": "VTA-1", "etapa_embudo": "5. Cierre", "empresa_nombre": "Ferretería El Clavo"},
                          {"venta_id": "VTA-2", "etapa_embudo": "2. Contacto", "empresa_nombre": "Meta · SAVA Basic 2"}])
    shown, closed = cg.link_sales(plan, sales)
    assert closed == {"1"}
    assert shown["items"][0]["hecho"] and not shown["items"][1]["hecho"]
    assert shown["items"][0]["cliente"] == "Ferretería El Clavo"
    assert not plan["items"][0]["hecho"]  # el plan guardado no cambia
    assert json.loads(cg.dump_plan(plan))["items"][0]["venta_id"] == "VTA-1"
