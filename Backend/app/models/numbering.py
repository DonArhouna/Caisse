from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, unique_active_index


class NumberingSeries(Base, CommonMixin):
    """Série de numérotation séquentielle par société/site/document."""

    __tablename__ = "numbering_series"

    __table_args__ = (unique_active_index("uq_numbering_series_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # invoice, ticket, sale_order…
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    prefix: Mapped[str | None] = mapped_column(String(20), nullable=True)
    suffix: Mapped[str | None] = mapped_column(String(20), nullable=True)
    initial_value: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    current_value: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    padding: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    format_example: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    company = relationship("Company", backref="numbering_series")
    site = relationship("Site", backref="numbering_series")
