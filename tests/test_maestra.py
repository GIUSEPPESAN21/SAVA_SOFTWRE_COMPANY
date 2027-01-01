"""Ingreso con la clave maestra: oculto, opcional y con freno; Google sigue siendo la puerta normal."""
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from sava_app import maestra
from sava_app.flow import Outcome

APP = str(Path(__file__).resolve().parents[1] / "app.py")
CLAVE = "maestra-inventada-7"
SECRETOS = {
    "github": {"database_token": "t" * 30},
    "app": {"admin_email": "lider@example.com"},
    "auth": {"redirect_uri": "https://x.example/oauth2callback", "cookie_secret": "s" * 32, "client_id": "a",
             "client_secret": "b", "server_metadata_url": "https://accounts.example/x"},
}


class MaestraTests(unittest.TestCase):
    def setUp(self):
        st.cache_resource.clear()

    def app(self, oculta=True, clave=CLAVE):
        at = AppTest.from_file(APP, default_timeout=60)
        for k, v in SECRETOS.items():
            at.secrets[k] = v
        if clave:
            at.secrets["MASTER_PASSWORD"] = clave
        if oculta:
            at.query_params["maestra"] = "1"
        return at.run()

    def entrar(self, at, clave):
        at.text_input[0].input(clave)
        return at.button[0].click().run()

    def test_portada_normal_no_cambia(self):
        for at in (self.app(oculta=False), self.app(clave="")):
            self.assertFalse(at.text_input)
            self.assertEqual([b.label for b in at.button], ["Iniciar sesión con Google"])

    def test_abre_como_lider_y_se_cierra_si_cambia_la_clave(self):
        vistos = []

        def abrir(store, config, email, state):
            vistos.append(email)
            return Outcome("denied", "fin de la prueba")

        with patch("sava_app.flow.open_session", abrir):
            at = self.entrar(self.app(), "maestra-inventada-8")
            self.assertEqual(at.error[0].value, "Clave incorrecta.")
            self.assertEqual(vistos, [])
            at = self.entrar(at, CLAVE)
            self.assertEqual(vistos, ["lider@example.com"])
            at.secrets["MASTER_PASSWORD"] = "maestra-cambiada-9"
            at.run()
            self.assertEqual(len(vistos), 1)

    def test_freno(self):
        at = self.app()
        for _ in range(10):
            at = self.entrar(at, "mala")
        at = self.entrar(at, CLAVE)
        self.assertIn("Demasiados intentos", at.error[0].value)

    def test_clave_corta_no_sirve(self):
        self.assertFalse(maestra.coincide("corta", "corta"))
