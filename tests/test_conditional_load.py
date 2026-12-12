"""Recarga condicional: si el libro no cambió, GitHub responde 304 y no se descarga ni se vuelve a leer el Excel."""
import unittest

from sava_app import session
from sava_app.data import append_unique
from sava_app.schema import serialize_workbook
from tests.support import FakeGitHub, make_store, serialized_sample


class ConditionalLoadTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)
        self.now = [0.0]
        self.clock = lambda: self.now[0]

    def test_unchanged_workbook_is_reused_after_ttl(self):
        state = {}
        first = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        self.assertTrue(first.etag)
        self.now[0] += session.CACHE_TTL_SECONDS + 1
        second = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        self.assertIs(second, first)
        self.assertEqual(self.fake.not_modified, 1)

    def test_changed_workbook_is_downloaded_again(self):
        state = {}
        first = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        changed = self.fake.workbook()
        changed["0_Parametros"] = append_unique(changed["0_Parametros"], "clave", {"clave": "x.nueva", "valor": "1", "descripcion": ""})
        self.fake.files["data/sava_company.xlsx"] = serialize_workbook(changed)
        self.now[0] += session.CACHE_TTL_SECONDS + 1
        second = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        self.assertIsNot(second, first)
        self.assertIn("x.nueva", set(second["0_Parametros"]["clave"]))
        self.assertEqual(self.fake.not_modified, 0)

    def test_force_and_other_identity_always_download(self):
        state = {}
        first = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        forced = session.get_workbook(state, self.store, "uno@example.test", force=True, clock=self.clock)
        self.assertIsNot(forced, first)
        other = session.get_workbook(state, self.store, "dos@example.test", clock=self.clock)
        self.assertIsNot(other, forced)
        self.assertEqual(self.fake.not_modified, 0)

    def test_write_after_conditional_reuse_still_uses_current_sha(self):
        state = {}
        first = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        self.now[0] += session.CACHE_TTL_SECONDS + 1
        reused = session.get_workbook(state, self.store, "uno@example.test", clock=self.clock)
        self.store.hint = reused
        result = self.store.update_sheet("0_Parametros", lambda f: append_unique(f, "clave", {"clave": "y.otra", "valor": "2", "descripcion": ""}))
        self.assertEqual(result.status, "saved")
        self.assertEqual(result.attempts, 1)
        self.assertEqual(self.fake.sha(), result.sha)
        self.assertIs(reused, first)


if __name__ == "__main__":
    unittest.main()
