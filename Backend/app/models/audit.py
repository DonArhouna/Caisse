from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin


class AuditEntry(Base, CommonMixin):
    """Journal d'audit : actions sensibles et métier (ouverture/fermeture caisse, écritures stock, taxes, Sage…)."""

    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    company_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("companies.id"), nullable=True, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # ouverture_caisse, fermeture_caisse, mouvement_stock, etc.
    resource_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # cash_session, stock_movement, sage_sync
    resource_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    details: Mapped[str | None] = mapped_column(String(10000), nullable=True)  # JSON détaillé de l'action
    ip_address: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)

    actor = relationship("User", foreign_keys=[actor_user_id])
