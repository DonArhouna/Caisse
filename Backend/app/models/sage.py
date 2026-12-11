from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin


class SageMapping(Base, CommonMixin):
    """Mapping configurable de l'intégration Sage : plan comptable, familles, journaux, taxes, type d'écriture."""

    __tablename__ = "sage_mappings"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    mapping_type: Mapped[str] = mapped_column(String(30), nullable=False)  # account, family, journal, tax, write_type
    external_code: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # code externe Sage (compte, famille, journal…)
    internal_code: Mapped[str] = mapped_column(String(50), nullable=False)  # code interne (produit, famille, taxe…)
    internal_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    direction: Mapped[str] = mapped_column(String(10), default="dr", nullable=False)  # dr / cr pour écritures
    account_code: Mapped[str | None] = mapped_column(String(20), nullable=True)  # compte comptable Sage
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SageSyncJob(Base, CommonMixin):
    """Job de synchronisation Sage : file async, retries, journal."""

    __tablename__ = "sage_sync_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    job_type: Mapped[str] = mapped_column(String(30), nullable=False)  # full_sync, incremental, close_caisse, retry
    resource_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # cash_session, invoice, supplier_invoice
    resource_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="queued", nullable=False
    )  # queued, running, success, failed, cancelled
    payload: Mapped[str | None] = mapped_column(String(10000), nullable=True)  # JSON des données à synchroniser
    result: Mapped[str | None] = mapped_column(String(10000), nullable=True)  # JSON résultat / erreur
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    company = relationship("Company", backref="sage_sync_jobs")


class SageExportFile(Base, CommonMixin):
    """Fichier d'export Sage (CSV/TXT/XML) généré : chemin, contenu résumé, statut."""

    __tablename__ = "sage_export_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("sage_sync_jobs.id"), nullable=True, index=True)
    export_type: Mapped[str] = mapped_column(String(30), nullable=False)  # journal, etat, ecriture, listing
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)  # csv, txt, xml
    status: Mapped[str] = mapped_column(String(20), default="generated", nullable=False)  # generated, uploaded, error
    records_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    company = relationship("Company", backref="sage_export_files")
