"""Service des fichiers uploadés (images produit) avec en-têtes de cache longs.

Les clés sont des UUID générés à l'upload : le contenu d'une URL ne change jamais,
d'où `immutable` + 1 an. Un remplacement d'image crée une nouvelle clé, donc les
anciennes URL restent valides et le cache n'est jamais servi périmé.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from app.services.storage import StorageError, get_storage

router = APIRouter(prefix="/media", tags=["media"])

_CACHE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}
_CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


@router.get("/{key:path}", summary="Image uploadée (cache long)")
async def get_media(key: str):
    storage = get_storage()
    try:
        path = storage.absolute_path(key)
        if path is not None and path.is_file():
            return FileResponse(
                path,
                media_type=_CONTENT_TYPES.get(Path(key).suffix.lower(), "application/octet-stream"),
                headers=_CACHE_HEADERS,
            )
        data = storage.read(key)
    except StorageError as exc:
        raise HTTPException(status_code=404, detail="Fichier introuvable") from exc
    content_type = _CONTENT_TYPES.get(Path(key).suffix.lower(), "application/octet-stream")
    return Response(content=data, media_type=content_type, headers=_CACHE_HEADERS)
