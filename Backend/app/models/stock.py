"""Stock : niveaux par dépôt, journal **append-only**, transferts et inventaires.

Règles structurelles :

- `stock_levels` porte la quantité par (article, dépôt) et le coût moyen pondéré.
  C'est la seule table modifiable du stock : tout passe par
  `app.services.stock.apply_movement()`, qui écrit **en même temps** une ligne de
  `stock_movements`.
- `stock_movements` est un journal immuable : un trigger PostgreSQL interdit
  `UPDATE` et `DELETE` (voir la migration), donc l'historique ne peut pas être
  réécrit, même par un bug applicatif.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, now_utc, unique_active_index

# Types de mouvement acceptés (le service refuse tout autre code).
MOVEMENT_TYPES: tuple[str, ...] = (
    "receipt",  # réception fournisseur
    "sale",  # vente
    "adjustment",  # ajustement manuel
    "loss",  # perte / casse
    "customer_return",  # retour client
    "supplier_return",  # retour fournisseur
    "transfer_out",  # sortie de dépôt (transfert)
    "transfer_in",  # entrée de dépôt (transfert)
    "inventory",  # écart d'inventaire
)

# Signe attendu par type (les ajustements et inventaires peuvent aller dans les deux sens).
SIGNED_TYPES: dict[str, int] = {
    "receipt": 1,
    "customer_return": 1,
    "transfer_in": 1,
    "sale": -1,
    "loss": -1,
    "supplier_return": -1,
    "transfer_out": -1,
}


class StockLevel(Base, CommonMixin):
    """Niveau de stock d'un article dans un dépôt (quantité, réservé, CMUP)."""

    __tablename__ = "stock_levels"

    __table_args__ = (
        unique_active_index(
            "uq_stock_levels_company_product_warehouse_active",
            "company_id",
            "product_id",
            "warehouse_id",
        ),
        Index("ix_stock_levels_company_warehouse", "company_id", "warehouse_id"),
    )

    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)

    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    quantity_reserved: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    # Coût moyen pondéré unitaire (4 décimales : les CMUP se moyennent longtemps).
    average_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)
    last_counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    product = relationship("Product", back_populates="stock_levels")
    warehouse = relationship("Warehouse", backref="stock_levels")

    @property
    def available(self) -> Decimal:
        return Decimal(self.quantity or 0) - Decimal(self.quantity_reserved or 0)

    @property
    def value(self) -> Decimal:
        return (Decimal(self.quantity or 0) * Decimal(self.average_cost or 0)).quantize(Decimal("0.01"))


class StockMovement(Base, CommonMixin):
    """Mouvement de stock : journal **append-only** (aucune modification, aucune suppression)."""

    __tablename__ = "stock_movements"

    __table_args__ = (
        Index("ix_stock_movements_company_product_date", "company_id", "product_id", "occurred_at"),
        Index("ix_stock_movements_company_warehouse_date", "company_id", "warehouse_id", "occurred_at"),
    )

    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)

    movement_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    # Quantité **signée** : positive en entrée, négative en sortie.
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_before: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_after: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)

    # Coût unitaire appliqué et valeur signée du mouvement (valorisation datée).
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"), nullable=False)

    # Document source : type logique + identifiant + référence lisible.
    source_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reference: Mapped[str | None] = mapped_column(String(50), nullable=True)

    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    product = relationship("Product", backref="stock_movements")
    warehouse = relationship("Warehouse", backref="stock_movements")


class StockTransfer(Base, CommonMixin):
    """Transfert entre dépôts : brouillon → expédié (en transit) → reçu."""

    __tablename__ = "stock_transfers"

    __table_args__ = (unique_active_index("uq_stock_transfers_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    from_warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    to_warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(20), default="draft", nullable=False
    )  # draft, shipped, received, cancelled
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shipped_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    received_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)

    lines = relationship("StockTransferLine", back_populates="transfer", cascade="all, delete-orphan")
    from_warehouse = relationship("Warehouse", foreign_keys=[from_warehouse_id])
    to_warehouse = relationship("Warehouse", foreign_keys=[to_warehouse_id])


class StockTransferLine(Base, CommonMixin):
    """Ligne de transfert : quantité expédiée et quantité réellement reçue."""

    __tablename__ = "stock_transfer_lines"

    transfer_id: Mapped[int] = mapped_column(Integer, ForeignKey("stock_transfers.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_shipped: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)

    transfer = relationship("StockTransfer", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id])

    @property
    def discrepancy(self) -> Decimal:
        return Decimal(self.quantity_shipped or 0) - Decimal(self.quantity_received or 0)


class StockCount(Base, CommonMixin):
    """Session d'inventaire par dépôt : comptage puis validation (ajustements)."""

    __tablename__ = "stock_counts"

    __table_args__ = (unique_active_index("uq_stock_counts_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    site_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sites.id"), nullable=True, index=True)
    warehouse_id: Mapped[int] = mapped_column(Integer, ForeignKey("warehouses.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)  # draft, validated, cancelled
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)

    lines = relationship("StockCountLine", back_populates="count", cascade="all, delete-orphan")
    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id])


class StockCountLine(Base, CommonMixin):
    """Ligne d'inventaire : quantité attendue (théorique) et quantité comptée."""

    __tablename__ = "stock_count_lines"

    count_id: Mapped[int] = mapped_column(Integer, ForeignKey("stock_counts.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    expected_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), nullable=False)
    counted_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)

    count = relationship("StockCount", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id])

    @property
    def difference(self) -> Decimal | None:
        if self.counted_quantity is None:
            return None
        return Decimal(self.counted_quantity) - Decimal(self.expected_quantity or 0)
