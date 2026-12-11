import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, unique_active_index


class Product(Base, CommonMixin):
    """Article : SKU, désignation, catégorie, image, prix, taxe, code-barres, stock.

    Tous les montants sont en `Numeric` (jamais de `float`) ; l'arrondi suit les
    décimales de la devise de la société.
    """

    __tablename__ = "products"

    __table_args__ = (
        unique_active_index("uq_products_company_code_active", "company_id", "code"),
        unique_active_index(
            "uq_products_company_barcode_active",
            "company_id",
            "barcode",
            condition="barcode IS NOT NULL AND deleted_at IS NULL",
        ),
        Index("ix_products_company_name", "company_id", "name"),
    )

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # SKU interne
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    warehouse_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    category_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("categories.id"), nullable=True, index=True)

    # Images (clés du StorageBackend ; servies par /media/{clé}).
    image_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    image_thumbnail_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    image_content_type: Mapped[str | None] = mapped_column(String(50), nullable=True)

    barcode: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    barcode_type: Mapped[str] = mapped_column(String(20), default="ean13", nullable=False)
    qr_payload: Mapped[str | None] = mapped_column(String(500), nullable=True)

    unit_of_measure: Mapped[str] = mapped_column(String(20), default="piece", nullable=False)
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    sale_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    sale_price_incl_tax: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)  # CMUP

    tax_code_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tax_codes.id"), nullable=True, index=True
    )
    supplier_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("suppliers.id"), nullable=True, index=True)

    stock_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    stock_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    stock_reorder: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)

    tracks_expiry: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    shelf_life_days: Mapped[int | None] = mapped_column(Integer, nullable=True)

    has_variants: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_sold_by_unit: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    weight: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    company = relationship("Company", backref="products")
    default_warehouse = relationship("Warehouse", foreign_keys=[warehouse_id], backref="warehouse_products")
    category = relationship("Category", foreign_keys=[category_id], backref="products")
    tax_code = relationship("TaxCode", foreign_keys=[tax_code_id])
    supplier = relationship("Supplier", foreign_keys=[supplier_id], backref="products")
    stock_levels = relationship("StockLevel", back_populates="product", cascade="all, delete-orphan")
    variants = relationship("ProductVariant", back_populates="product", cascade="all, delete-orphan")

    @property
    def display_name(self) -> str:
        return self.name


class ProductVariant(Base, CommonMixin):
    """Variante optionnelle d'un article (taille, couleur…) avec son propre code-barres."""

    __tablename__ = "product_variants"

    __table_args__ = (
        unique_active_index("uq_product_variants_company_code_active", "company_id", "code"),
        unique_active_index(
            "uq_product_variants_company_barcode_active",
            "company_id",
            "barcode",
            condition="barcode IS NOT NULL AND deleted_at IS NULL",
        ),
    )

    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    attributes: Mapped[str | None] = mapped_column(String(1000), nullable=True)  # JSON {taille: "M"}
    barcode: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    price_override: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    product = relationship("Product", back_populates="variants")
