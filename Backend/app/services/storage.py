"""Stockage de fichiers derrière une interface remplaçable.

`LocalStorageBackend` écrit sous `UPLOAD_DIR` ; `S3StorageBackend` documente le
point d'extension (même contrat, à brancher avec boto3/aioboto3 en production).
Les clés sont générées côté applicatif (UUID) et validées : aucune remontée de
répertoire n'est possible via une clé contrôlée par le client.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import settings

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.\-]*$")


class StorageError(RuntimeError):
    """Erreur de stockage (clé invalide, fichier absent)."""


def validate_key(key: str) -> str:
    if not key or ".." in key or key.startswith("/") or not _KEY_PATTERN.match(key):
        raise StorageError(f"Clé de stockage invalide : {key!r}")
    return key


class StorageBackend(ABC):
    """Contrat minimal : écrire, lire, supprimer, exposer une URL publique."""

    @abstractmethod
    def save(self, key: str, data: bytes) -> None: ...

    @abstractmethod
    def read(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def url(self, key: str) -> str: ...

    def absolute_path(self, key: str) -> Path | None:
        """Chemin local si le backend en a un (sert les `FileResponse`)."""
        return None


class LocalStorageBackend(StorageBackend):
    """Stockage sur disque (développement, petite installation)."""

    def __init__(self, root: str | Path, *, url_prefix: str) -> None:
        self.root = Path(root)
        self.url_prefix = url_prefix.rstrip("/")
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / validate_key(key)

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise StorageError(f"Fichier introuvable : {key}")
        return path.read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.is_file():
            path.unlink()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def url(self, key: str) -> str:
        return f"{self.url_prefix}/{key}"

    def absolute_path(self, key: str) -> Path | None:
        return self._path(key)


class S3StorageBackend(StorageBackend):
    """Extension S3/R2 : même contrat, à implémenter avec boto3/aioboto3.

    Volontairement non fonctionnel tant que l'infrastructure n'existe pas :
    mieux vaut une erreur explicite qu'un stockage local silencieux en production.
    """

    def __init__(self, *, bucket: str, region: str | None = None, endpoint_url: str | None = None) -> None:
        self.bucket = bucket
        self.region = region
        self.endpoint_url = endpoint_url

    def _not_configured(self) -> StorageError:
        return StorageError(
            "S3StorageBackend n'est pas encore branché : installer aioboto3 et implémenter save/read/delete"
        )

    def save(self, key: str, data: bytes) -> None:
        raise self._not_configured()

    def read(self, key: str) -> bytes:
        raise self._not_configured()

    def delete(self, key: str) -> None:
        raise self._not_configured()

    def exists(self, key: str) -> bool:
        raise self._not_configured()

    def url(self, key: str) -> str:
        return f"{self.endpoint_url or f'https://{self.bucket}.s3.{self.region or "eu-west-1"}.amazonaws.com'}/{key}"


_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        _storage = LocalStorageBackend(
            settings.upload_dir, url_prefix=f"{settings.api_prefix}{settings.upload_url_prefix}"
        )
    return _storage


def reset_storage() -> None:
    """Réinitialise le singleton (tests, changement de répertoire)."""
    global _storage
    _storage = None
