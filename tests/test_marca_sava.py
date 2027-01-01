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


def test_portada_con_logo_lema_y_contacto():
    html = theme.login_hero_html()
    assert branding.LEMA in html and 'alt="SAVA SOFTWARE"' in html and "data:image/png;base64," in html
    assert html.count('target="_blank" rel="noopener noreferrer"') == 3


def test_visita_gratis_se_muestra_sin_cambiar_los_datos():
    from sava_app.schema import CLIENT_EVENT_TYPES, META_INDICATORS, SALE_STAGES, shown
    for value in SALE_STAGES + CLIENT_EVENT_TYPES + META_INDICATORS:
        assert "iagnóstico" not in shown(value)
    assert shown("3. Diagnóstico 30m") == "3. Visita gratis" and "3. Diagnóstico 30m" in SALE_STAGES
    assert shown("5. Cierre") == "5. Cierre" and shown(None) == ""


def test_ningun_mensaje_a_clientes_dice_diagnostico():
    from sava_app import outreach
    row = {"giro": "Otro", "negocio_nombre": "Negocio", "contacto_nombre": "", "autorizacion_medio": ""}
    messages = [outreach.template_message(row, "Joseph", step) for step in (1, 2)] + [m for _, m in outreach._CLIENT_MESSAGES]
    assert not any("diagnóstic" in m.lower() for m in messages)
    assert "visita gratis" in messages[1]
