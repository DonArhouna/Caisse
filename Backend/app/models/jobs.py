"""Jobs d'arrière-plan (arq) : état, propriétaire et fichier résultat.

Une ligne par tâche : le demandeur peut suivre l'avancement via `GET /jobs/{id}`
et télécharger le fichier produit tant qu'il n'a pas expiré. L'accès est limité
au demandeur (ou au super-utilisateur) et à sa société.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.common import AuditMixin


class BackgroundJob(Base, AuditMixin):
    """Tâche asynchrone : type, statut, propriétaire, fichier produit."""

    __tablename__ = "background_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # queued → running → done | failed
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    owner_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    params: Mapped[str | None] = mapped_column(String(2000), nullable=True)  # JSON descriptif
    result_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    result_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
