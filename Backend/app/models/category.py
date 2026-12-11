from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, unique_active_index


class Category(Base, CommonMixin):
    """Catégorie d'articles : nom, description, image, hiérarchie (parent)."""

    __tablename__ = "categories"

    __table_args__ = (unique_active_index("uq_categories_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("categories.id"), nullable=True, index=True)
    image_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    color: Mapped[str | None] = mapped_column(String(9), nullable=True)  # #RRGGBB ou #RRGGBBAA
    icon: Mapped[str | None] = mapped_column(String(50), nullable=True)  # nom d'icône lucide
    depth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # profondeur dans l'arbre
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    children = relationship("Category", back_populates="parent")
    parent = relationship(
        "Category",
        foreign_keys=[parent_id],
        remote_side="Category.id",
        back_populates="children",
    )
