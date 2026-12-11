"""Traitement des images produit.

Défenses appliquées :

1. **Type réel** vérifié par *magic bytes* (jamais l'extension ni le
   `Content-Type` du client) ;
2. **taille** limitée avant tout décodage (`MAX_UPLOAD_SIZE_MB`) ;
3. ré-encodage complet avec Pillow : l'image de sortie est créée de zéro, donc
   **aucune métadonnée EXIF/GPS n'est conservée** (pas de charge utile cachée) ;
4. redimensionnement borné et **miniature** générée pour les listes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, UnidentifiedImageError

from app.core.config import settings


class ImageValidationError(ValueError):
    """Fichier refusé (type, taille, contenu illisible)."""


@dataclass(frozen=True)
class ProcessedImage:
    main: bytes
    thumbnail: bytes
    content_type: str
    extension: str
    width: int
    height: int


# Signatures binaires des formats acceptés.
_MAGIC_PREFIXES: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)
_PIL_FORMAT_TO_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def looks_like_svg(data: bytes) -> bool:
    """Détecte un SVG (XML) : refusé explicitement, même s'il est bien formé.

    Un SVG est un document exécutable (scripts, `xlink:href` externes) : servi
    depuis notre origine, il permettrait une XSS stockée. On ne l'accepte pas,
    même renommé, et on répond un message dédié plutôt qu'un « format inconnu ».
    """
    head = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith(b"<?xml") or head.startswith(b"<svg") or b"<svg" in data[:2048].lower()


def detect_mime_type(data: bytes) -> str | None:
    """Type MIME réel d'après les magic bytes, ou None si non reconnu."""
    for prefix, mime in _MAGIC_PREFIXES:
        if data.startswith(prefix):
            return mime
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 6 and data[:3] == b"GIF":
        return "image/gif"
    return None


def _to_rgb(image: Image.Image) -> Image.Image:
    """Aplatit la transparence sur fond blanc (sortie JPEG déterministe)."""
    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        return background
    return image.convert("RGB")


def _fit(image: Image.Image, max_width: int, max_height: int) -> Image.Image:
    if image.width <= max_width and image.height <= max_height:
        return image
    copy = image.copy()
    copy.thumbnail((max_width, max_height), Image.LANCZOS)
    return copy


def process_image(data: bytes, *, allowed_mime_types: list[str] | None = None) -> ProcessedImage:
    """Valide, ré-encode (sans EXIF) et produit la miniature."""
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if not data:
        raise ImageValidationError("Fichier vide")
    if len(data) > max_bytes:
        raise ImageValidationError(f"Image trop volumineuse (max {settings.max_upload_size_mb} Mo)")

    if looks_like_svg(data):
        raise ImageValidationError("Format SVG interdit : utilisez un JPEG, PNG ou WebP")

    # Limite le nombre de pixels décodés (image « bombe » : 40 000 x 40 000 px).
    Image.MAX_IMAGE_PIXELS = settings.image_max_pixels

    allowed = allowed_mime_types or settings.allowed_image_mime_types_list
    mime = detect_mime_type(data)
    if mime is None:
        raise ImageValidationError("Format non reconnu : JPEG, PNG ou WebP attendu")
    if mime not in allowed:
        raise ImageValidationError(f"Type d'image non autorisé : {mime}")

    try:
        with Image.open(BytesIO(data)) as probe:
            probe.verify()  # détecte les fichiers tronqués / non-images
    except Image.DecompressionBombError as exc:
        raise ImageValidationError("Image trop grande : nombre de pixels excessif") from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ImageValidationError("Fichier image corrompu ou illisible") from exc

    try:
        with Image.open(BytesIO(data)) as source:
            fmt = (source.format or "").upper()
            if _PIL_FORMAT_TO_MIME.get(fmt) != mime:
                raise ImageValidationError("Contenu incohérent avec le type déclaré")
            source.load()
            rgb = _to_rgb(source)
            main_image = _fit(rgb, settings.image_max_width, settings.image_max_height)
            thumbnail = _fit(main_image, settings.image_thumbnail_size, settings.image_thumbnail_size)
            main_buffer = BytesIO()
            thumb_buffer = BytesIO()
            # `exif` n'est jamais recopié : l'image de sortie est une copie neuve.
            main_image.save(main_buffer, format="JPEG", quality=settings.image_quality, optimize=True)
            thumbnail.save(thumb_buffer, format="JPEG", quality=settings.image_quality, optimize=True)
    except Image.DecompressionBombError as exc:
        raise ImageValidationError("Image trop grande : nombre de pixels excessif") from exc
    except UnidentifiedImageError as exc:  # pragma: no cover - couvert ci-dessus
        raise ImageValidationError("Fichier image corrompu ou illisible") from exc

    return ProcessedImage(
        main=main_buffer.getvalue(),
        thumbnail=thumb_buffer.getvalue(),
        content_type="image/jpeg",
        extension="jpg",
        width=main_image.width,
        height=main_image.height,
    )


def build_image_keys(prefix: str = "products") -> tuple[str, str]:
    """Clés UUID pour l'image principale et sa miniature."""
    token = uuid.uuid4().hex
    return f"{prefix}/{token}.jpg", f"{prefix}/{token}_thumb.jpg"
