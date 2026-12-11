"""Images produit : validation par magic bytes, limite de taille, ré-encodage sans EXIF."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from app.core.config import settings
from app.services.images import ImageValidationError, detect_mime_type, process_image


def png_bytes(size: tuple[int, int] = (800, 600), color: tuple[int, int, int] = (10, 120, 200)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_with_exif(size: tuple[int, int] = (900, 700)) -> bytes:
    image = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation
    exif[0x010F] = "AppareilPhotoTest"
    buffer = BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def test_detect_mime_type_by_magic_bytes() -> None:
    assert detect_mime_type(png_bytes()) == "image/png"
    assert detect_mime_type(jpeg_with_exif()) == "image/jpeg"
    assert detect_mime_type(b"RIFF0000WEBPVP8 ") == "image/webp"
    assert detect_mime_type(b"%PDF-1.7") is None
    assert detect_mime_type(b"") is None


def test_plain_text_is_rejected() -> None:
    with pytest.raises(ImageValidationError):
        process_image(b"ceci n'est pas une image")


def test_fake_jpeg_renamed_is_rejected() -> None:
    fake = b"\xff\xd8\xff" + b"pas une vraie image jpeg" * 3
    with pytest.raises(ImageValidationError):
        process_image(fake)


def test_oversized_file_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_upload_size_mb", 1)
    payload = png_bytes() + b"\x00" * (1024 * 1024 + 10)
    with pytest.raises(ImageValidationError) as excinfo:
        process_image(payload)
    assert "trop volumineuse" in str(excinfo.value)


def test_valid_image_is_resized_and_thumbnailed(monkeypatch) -> None:
    monkeypatch.setattr(settings, "image_max_width", 400)
    monkeypatch.setattr(settings, "image_max_height", 400)
    monkeypatch.setattr(settings, "image_thumbnail_size", 120)

    processed = process_image(png_bytes(size=(1600, 1200)))
    assert processed.content_type == "image/jpeg"
    assert processed.extension == "jpg"
    assert processed.width <= 400 and processed.height <= 400

    with Image.open(BytesIO(processed.main)) as main_image:
        assert main_image.format == "JPEG"
        assert max(main_image.size) <= 400
    with Image.open(BytesIO(processed.thumbnail)) as thumb:
        assert max(thumb.size) <= 120


def test_exif_is_stripped() -> None:
    source = jpeg_with_exif()
    with Image.open(BytesIO(source)) as original:
        assert len(original.getexif()) >= 1

    processed = process_image(source)
    with Image.open(BytesIO(processed.main)) as cleaned:
        exif = cleaned.getexif()
        assert len(exif) == 0
        assert 0x010F not in exif


def test_gif_is_rejected_as_unsupported(monkeypatch) -> None:
    buffer = BytesIO()
    Image.new("P", (32, 32)).save(buffer, format="GIF")
    with pytest.raises(ImageValidationError):
        process_image(buffer.getvalue())
