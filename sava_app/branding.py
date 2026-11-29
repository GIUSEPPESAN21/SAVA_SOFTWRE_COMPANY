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
