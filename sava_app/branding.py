from pathlib import Path


BRAND_NAME = "SAVA SOFTWARE"
ASSET_DIRECTORY = Path(__file__).resolve().parent.parent / "assets"
LOGO_PATH = ASSET_DIRECTORY / "logo-sava.png"
ICON_PATH = ASSET_DIRECTORY / "icono-sava.png"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def load_logo():
    try:
        image = LOGO_PATH.read_bytes()
    except OSError as exc:
        raise RuntimeError(f"No se pudo cargar el logo oficial de SAVA: {LOGO_PATH.name}") from exc
    if not image.startswith(_PNG_SIGNATURE):
        raise RuntimeError("El archivo oficial del logo de SAVA no tiene un formato PNG válido.")
    return image


LOGO_WHITE_PATH = ASSET_DIRECTORY / "logo-sava-blanco.png"
LOGO_DARK_PATH = ASSET_DIRECTORY / "logo-sava-oscuro.png"
MARK_WHITE_PATH = ASSET_DIRECTORY / "colibri-blanco.png"
CARD_LOGO_PATH = ASSET_DIRECTORY / "sava-logo-tarjeta.png"
LEMA = "En SAVA llevamos la tecnología a tu negocio para hacerlo crecer"  # lema vigente desde el 24-dic-2026
TAGLINE = LEMA
WEB = "https://savasoftware.streamlit.app"
WHATSAPP = "573222074527"
INSTAGRAM = "https://www.instagram.com/savasoftware"


def data_uri(path):
    """Imagen como data-URI para incrustarla en HTML (nunca falla la página si falta el archivo)."""
    import base64
    try:
        return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")
    except OSError:
        return ""
