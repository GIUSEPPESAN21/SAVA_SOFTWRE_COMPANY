"""Lema nuevo y pie de marca de SAVA en el programa interno."""
from sava_app import branding, theme


def test_lema_nuevo():
    assert branding.LEMA == "SAVA lleva la tecnología a tu negocio para hacerlo crecer"
    assert branding.TAGLINE == branding.LEMA


def test_pie_con_enlace_whatsapp_e_instagram():
    pie = theme.footer_html()
    assert branding.LEMA in pie and "savasoftware.streamlit.app" in pie
    assert "https://wa.me/573222074527" in pie and "https://www.instagram.com/savasoftware" in pie
    assert pie.count('target="_blank" rel="noopener noreferrer"') == 3
    assert "322 207 4527" in pie and "@savasoftware" in pie and "data:image/png;base64," in pie
