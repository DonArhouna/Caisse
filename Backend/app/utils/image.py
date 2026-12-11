from typing import BinaryIO

from PIL import Image


def optimize_image(file: BinaryIO, max_width: int = 1200, max_height: int = 1200, quality: int = 85) -> bytes:
    """Redimensionne et compresse une image uploadée (JPEG/PNG/WebP)."""
    img = Image.open(file)
    # conversion RGB si nécessaire pour JPEG
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.thumbnail((max_width, max_height), Image.LANCZOS)
    out = BytesIO()
    fmt = "JPEG"
    # conserver WebP si présent
    if getattr(file, "name", "").lower().endswith((".webp", ".png")) or img.format == "WEBP":
        fmt = "WEBP"
    img.save(out, format=fmt, quality=quality)
    return out.getvalue()


class BytesIO(BinaryIO):
    """Conteneur in-memory simple pour les exemples ; en pratique, utiliser io.BytesIO."""

    def __init__(self):
        import io

        self._buf = io.BytesIO()

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def write(self, data: bytes) -> int:
        return self._buf.write(data)

    def getvalue(self) -> bytes:
        return self._buf.getvalue()
