"""Rendu des codes-barres (EAN-13, Code128) et QR en PNG et SVG."""

from io import BytesIO

import qrcode
import qrcode.image.svg
from barcode import EAN13, Code128
from barcode.writer import ImageWriter, SVGWriter


def generate_ean13_png(code: str) -> bytes:
    buffer = BytesIO()
    EAN13(code, writer=ImageWriter()).write(
        buffer,
        {"module_width": 0.25, "module_height": 12.0, "font_size": 8, "text_distance": 3.0, "quiet_zone": 2.0},
    )
    return buffer.getvalue()


def generate_ean13_svg(code: str) -> bytes:
    buffer = BytesIO()
    EAN13(code, writer=SVGWriter()).write(buffer, {"module_width": 0.25, "module_height": 12.0, "font_size": 8})
    return buffer.getvalue()


def generate_code128_png(data: str) -> bytes:
    """Génère un code-barres Code128 en PNG."""
    buffer = BytesIO()
    Code128(data, writer=ImageWriter()).write(
        buffer, {"module_width": 0.3, "module_height": 15.0, "font_size": 10, "write_text": False}
    )
    return buffer.getvalue()


def generate_barcode_png(code: str, barcode_type: str = "ean13") -> bytes:
    try:
        return generate_ean13_png(code) if barcode_type == "ean13" else generate_code128_png(code)
    except Exception:  # code non encodable en EAN-13 (longueur/contrôle) → repli Code128
        return generate_code128_png(code)


def generate_barcode_svg(code: str, barcode_type: str = "ean13") -> bytes:
    try:
        if barcode_type == "ean13":
            return generate_ean13_svg(code)
    except Exception:
        pass
    buffer = BytesIO()
    Code128(code, writer=SVGWriter()).write(buffer, {"module_width": 0.3, "module_height": 15.0})
    return buffer.getvalue()


def generate_qr_code(data: str, size: int = 250) -> bytes:
    """Génère un QR code PNG."""
    qr = qrcode.QRCode(version=None, box_size=10, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def generate_qr_svg(data: str) -> bytes:
    factory = qrcode.image.svg.SvgPathImage
    qr = qrcode.QRCode(version=None, box_size=10, border=2, image_factory=factory)
    qr.add_data(data)
    qr.make(fit=True)
    buffer = BytesIO()
    qr.make_image().save(buffer)
    return buffer.getvalue()
