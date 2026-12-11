import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Index, Integer, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def now_utc() -> datetime:
    return datetime.now(UTC)


def unique_active_index(
    name: str,
    *columns: str,
    condition: str = "deleted_at IS NULL",
) -> Index:
    """Index unique partiel : n'indexe que les lignes non supprimées (soft delete).

    Remplace les `UniqueConstraint(company_id, code)` : un enregistrement
    supprimé logiquement libère son code, sans perdre l'historique.
    """
    return Index(name, *columns, unique=True, postgresql_where=text(condition))


class AuditMixin:
    """Champs d'audit : horodatage, traçabilité utilisateur, soft delete."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        server_default=func.now(),
        onupdate=now_utc,
        nullable=False,
    )
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class CommonMixin(AuditMixin):
    """Champs communs standards : identifiant entier auto-incrémenté + audit."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)


class UUIDPrimaryKeyMixin:
    """Clé primaire UUID (tables de configuration exposées publiquement)."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


class BaseUUID(Base):
    """Base alternatif avec UUID si futur besoin ; à activer sélectivement."""

    __abstract__ = True
