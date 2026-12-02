"""Guardado rápido: con la copia de la sesión basta UN viaje a GitHub, y nunca se pisa un cambio ajeno."""
import unittest

from sava_app import session
from sava_app.data import replace_values, write_change
from sava_app.schema import text

from tests.support import LEADER, FakeGitHub, make_store, serialized_sample


def set_param(store, key, value):
    return write_change(store, LEADER, "0_Parametros", lambda f: replace_values(f, "clave", key, {"valor": value}),
                        "editar parámetro", key, value)


def param(fake, key):
    params = fake.workbook()["0_Parametros"]
    return text(params[params["clave"].map(text) == key].iloc[0]["valor"])


class FastWriteTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)
        self.store._sleep = lambda seconds: None
        self.calls = []
        original = self.store._request
        self.store._request = lambda method, *a, **k: (self.calls.append(method), original(method, *a, **k))[1]

    def test_save_with_session_copy_needs_a_single_request(self):
        self.store.hint = self.store.load()
        self.calls.clear()
        set_param(self.store, "precio.care_mensual_cop", "450000")
        self.assertEqual(self.calls, ["PUT"])
        self.assertEqual(param(self.fake, "precio.care_mensual_cop"), "450000")
        self.assertTrue(self.store.saved.sha)

    def test_stale_session_copy_rereads_and_keeps_the_other_persons_change(self):
        self.store.hint = self.store.load()          # copia de la sesión
        other = make_store(self.fake)
        set_param(other, "meta_personal.USR-E2.01", "Otra persona guardó primero")   # otra persona guarda primero
        self.calls.clear()
        set_param(self.store, "precio.care_mensual_cop", "450000")
        self.assertEqual(self.calls[:2], ["PUT", "GET"])     # 409 por versión vieja -> relee -> guarda
        self.assertEqual((param(self.fake, "meta_personal.USR-E2.01"), param(self.fake, "precio.care_mensual_cop")), ("Otra persona guardó primero", "450000"))

    def test_session_reuses_what_it_just_wrote(self):
        state = {}
        self.store.hint = session.get_workbook(state, self.store, "ceo@example.test")
        set_param(self.store, "precio.care_mensual_cop", "450000")
        session.remember(state, "ceo@example.test", self.store.saved)
        self.calls.clear()
        workbook = session.get_workbook(state, self.store, "ceo@example.test")
        self.assertEqual(self.calls, [])                     # sin volver a descargar
        params = workbook["0_Parametros"]
        self.assertEqual(text(params[params["clave"].map(text) == "precio.care_mensual_cop"].iloc[0]["valor"]), "450000")


if __name__ == "__main__":
    unittest.main()
