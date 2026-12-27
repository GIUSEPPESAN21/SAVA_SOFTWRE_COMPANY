"""Lema nuevo y pie de marca de SAVA en el programa interno."""
from sava_app import branding, theme


def test_lema_nuevo():
    assert branding.LEMA == "En SAVA llevamos la tecnología a tu negocio para hacerlo crecer"
    assert branding.TAGLINE == branding.LEMA


def test_pie_con_enlace_whatsapp_e_instagram():
    pie = theme.footer_html()
    assert branding.LEMA in pie and "savasoftware.streamlit.app" in pie
    assert "https://wa.me/573222074527" in pie and "https://www.instagram.com/savasoftware" in pie
    assert pie.count('target="_blank" rel="noopener noreferrer"') == 3
    assert pie.count("Da clic aquí</a>") == 2 and "data:image/png;base64," in pie


def test_portada_con_lema_vigente_y_pie_que_se_acomoda_al_espacio():
    hero = theme.login_hero_html()
    assert "En SAVA llevamos la tecnología a tu negocio para hacerlo crecer" in hero and "Lleva La" not in hero
    panel = theme.login_panel_html("SAVA <b>")
    assert "SAVA &lt;b&gt;" in panel  # todo texto se escapa
    pie = theme.footer_html()
    assert pie.startswith('<div class="sv-foot-wrap">')  # el pie mide su propio ancho: en una columna angosta se apila
    assert "@container sv-foot (max-width:760px)" in theme.CSS
