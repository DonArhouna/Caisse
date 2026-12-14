import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.common import CommonMixin, unique_active_index


class LegalizationCountry(Base, CommonMixin):
    """Pays de légalisation : format fiscal, devise par défaut, règles de numérotation."""

    __tablename__ = "legalization_countries"

    code: Mapped[str] = mapped_column(String(3), unique=True, nullable=False, index=True)  # ISO alpha-3
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False)  # ISO 4217
    default_nif_format: Mapped[str | None] = mapped_column(String(50), nullable=True)
    default_rccm_format: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fiscal_id_pattern: Mapped[str | None] = mapped_column(String(100), nullable=True)
    numbering_rules: Mapped[str | None] = mapped_column(String(4000), nullable=True)  # JSON léger
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Currency(Base, CommonMixin):
    """Devise de référence : code ISO, symbole, décimales, séparateurs."""

    __tablename__ = "currencies"

    code: Mapped[str] = mapped_column(String(3), unique=True, nullable=False, index=True)  # ISO 4217
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    symbol: Mapped[str] = mapped_column(String(10), nullable=False)
    decimals: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    thousands_sep: Mapped[str] = mapped_column(String(1), default=",", nullable=False)
    decimal_sep: Mapped[str] = mapped_column(String(1), default=".", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CurrencyRate(Base, CommonMixin):
    """Taux de change daté entre une devise et la devise de référence."""

    __tablename__ = "currency_rates"

    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"), nullable=False, index=True)
    base_currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("currencies.code"), nullable=False, index=True
    )
    rate: Mapped[float] = mapped_column(Numeric(12, 6), nullable=False)
    rate_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PaymentMethod(Base, CommonMixin):
    """Moyen de paiement configurable par société (espèces, carte, virement…)."""

    __tablename__ = "payment_methods"

    __table_args__ = (unique_active_index("uq_payment_methods_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    requires_reference: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_cash: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Company(Base, CommonMixin):
    """Société : raison sociale, pays/légalisation, devise, exercice fiscal, paramètres Sage."""

    __tablename__ = "companies"

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    country_code: Mapped[str | None] = mapped_column(
        String(3), ForeignKey("legalization_countries.code"), nullable=True, index=True
    )
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"), nullable=False, index=True)
    # FK ajoutée après création (cycle companies ↔ tax_regimes).
    tax_regime_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "tax_regimes.id",
            use_alter=True,
            name="fk_companies_tax_regime_id_tax_regimes",
        ),
        nullable=True,
        index=True,
    )  # régime de taxe par défaut
    fiscal_year_start_month: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    fiscal_year_end_month: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    addresses: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    vat_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Codes-barres internes : préfixe EAN-13 propre à la société + séquence atomique.
    barcode_prefix: Mapped[str] = mapped_column(String(8), default="20", nullable=False)
    barcode_sequence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Planche d'étiquettes par défaut (voir app/services/labels.py).
    label_sheet_format: Mapped[str] = mapped_column(String(30), default="a4_3x8", nullable=False)
    # Paramètre société : autoriser ou non une sortie qui rend le stock négatif (faux par défaut).
    allow_negative_stock: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    # Paramètre société : clôture de caisse « à l'aveugle » (théorique masqué avant saisie).
    blind_cash_closing: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    legalization_country = relationship("LegalizationCountry", foreign_keys=[country_code], backref="companies")
    default_currency = relationship("Currency", foreign_keys=[currency_code], backref="companies")
    default_tax_regime = relationship("TaxRegime", foreign_keys=[tax_regime_id], backref="default_for_companies")
    tax_codes = relationship(
        "TaxCode", back_populates="company", foreign_keys="TaxCode.company_id", cascade="all, delete-orphan"
    )
    tax_regimes = relationship(
        "TaxRegime", back_populates="company", foreign_keys="TaxRegime.company_id", cascade="all, delete-orphan"
    )


class Site(Base, CommonMixin):
    """Site / établissement / point de vente, rattaché à une société."""

    __tablename__ = "sites"

    __table_args__ = (unique_active_index("uq_sites_company_code_active", "company_id", "code"),)

    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    address: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    company = relationship("Company", backref="sites")


class Warehouse(Base, CommonMixin):
    """Dépôt : rattaché à un site ; le stock est géré par dépôt."""

    __tablename__ = "warehouses"

    __table_args__ = (unique_active_index("uq_warehouses_site_code_active", "site_id", "code"),)

    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    address: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sage_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sage_sync_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    sage_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    site = relationship("Site", backref="warehouses")


class CashRegister(Base, CommonMixin):
    """Caisse : rattachée à un site, avec dépôt de vente par défaut et configuration d'impression."""

    __tablename__ = "cash_registers"

    __table_args__ = (unique_active_index("uq_cash_registers_site_code_active", "site_id", "code"),)

    code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    site_id: Mapped[int] = mapped_column(Integer, ForeignKey("sites.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    default_warehouse_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("warehouses.id"), nullable=True, index=True
    )
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    receipt_printer_type: Mapped[str] = mapped_column(String(30), default="browser", nullable=False)
    receipt_print_width_mm: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    logo_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    settings: Mapped[str | None] = mapped_column(String(4000), nullable=True)

    site = relationship("Site", backref="cash_registers")
    default_warehouse = relationship("Warehouse", foreign_keys=[default_warehouse_id], backref="cash_registers")


class Group(Base, CommonMixin):
    """Groupe organisationnel (optionnel) : agrège plusieurs sociétés."""

    __tablename__ = "groups"

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
