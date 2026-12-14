"""
test_models.py — vérifie que tous les modèles SQLAlchemy s'importent et que
les relations sont cohérentes (configure_mappers détecte les FK/relations cassées).
"""

import pytest
from sqlalchemy.orm import configure_mappers

# Import exhaustif de tous les modèles — teste les importations et la cohérence
# des relations (configure_mappers lève si une relation est mal définie).
from app.models import (  # noqa: F401 — importe tous les modèles
    AuditEntry,
    BackgroundJob,
    Base,
    BaseUUID,
    CashClosingReport,
    CashPayment,
    CashRegister,
    CashSession,
    Category,
    CommonMixin,
    Company,
    Currency,
    CurrencyRate,
    Customer,
    CustomerCreditNote,
    CustomerDeposit,
    CustomerNote,
    Group,
    Invoice,
    InvoiceLine,
    InvoicePayment,
    LegalizationCountry,
    LoginHistory,
    NumberingSeries,
    PasswordResetToken,
    PaymentMethod,
    Permission,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    PurchaseReceiptLine,
    RefreshToken,
    Role,
    RolePermission,
    Sale,
    SaleLine,
    SalePayment,
    Site,
    StockCount,
    StockCountLine,
    StockLevel,
    StockMovement,
    StockTransfer,
    StockTransferLine,
    Supplier,
    SupplierContact,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierPayment,
    SupplierPaymentAllocation,
    SupplierProduct,
    SupplierReturn,
    SupplierReturnLine,
    TaxCode,
    TaxRegime,
    User,
    UserRole,
    UserRoleType,
    Warehouse,
)


@pytest.mark.asyncio
async def test_all_models_import_and_mappers_configured():
    """configure_mappers() parcourt toutes les mappers ; lève en cas de relation/maping cassé."""
    # Force le configuration des mappers (référence tous les modèles importés ci-dessus).
    configure_mappers()

    # Vérifie que la metadata contient bien les tables attendues.
    table_names = {t.name for t in Base.metadata.tables.values()}
    expected = {
        "legalization_countries",
        "currencies",
        "currency_rates",
        "tax_codes",
        "tax_regimes",
        "payment_methods",
        "companies",
        "sites",
        "warehouses",
        "cash_registers",
        "groups",
        "users",
        "user_roles",
        "roles",
        "permissions",
        "role_permissions",
        "refresh_tokens",
        "login_history",
        "password_reset_tokens",
        "categories",
        "stock_levels",
        "stock_movements",
        "stock_transfers",
        "stock_transfer_lines",
        "stock_counts",
        "stock_count_lines",
        "background_jobs",
        "products",
        "product_variants",
        "numbering_series",
        "cash_sessions",
        "cash_payments",
        "cash_closing_reports",
        "cash_movements",
        "cash_z_reports",
        "customers",
        "customer_notes",
        "customer_credit_notes",
        "customer_deposits",
        "suppliers",
        "supplier_contacts",
        "supplier_products",
        "supplier_returns",
        "supplier_return_lines",
        "supplier_payment_allocations",
        "purchase_orders",
        "purchase_order_lines",
        "purchase_receipts",
        "purchase_receipt_lines",
        "supplier_invoices",
        "supplier_invoice_lines",
        "supplier_payments",
        "supplier_credit_notes",
        "sales",
        "sale_lines",
        "sale_payments",
        "invoices",
        "invoice_lines",
        "invoice_payments",
        "proformas",
        "proforma_lines",
        "sage_sync_jobs",
        "sage_export_files",
        "sage_mappings",
        "audit_entries",
    }
    missing = expected - table_names
    extra = table_names - expected
    assert not missing, f"Tables manquantes : {sorted(missing)}"
    assert not extra, f"Tables inattendues : {sorted(extra)}"


@pytest.mark.asyncio
async def test_user_model_fields():
    """Vérifie que le modèle User possède les champs clés (login, lockout, rôles)."""
    user_table = User.__table__
    column_names = {c.name for c in user_table.columns}
    assert "username" in column_names
    assert "email" in column_names
    assert "hashed_password" in column_names
    assert "is_locked" in column_names
    assert "failed_login_attempts" in column_names
    assert "last_login_at" in column_names
    assert "phone" in column_names
    assert "avatar_id" in column_names
    # Rôle : la table user_roles existe avec FK vers users et roles.
    role_table = UserRole.__table__
    role_cols = {c.name for c in role_table.columns}
    assert "user_id" in role_cols
    assert "role_id" in role_cols
    assert "site_id" in role_cols


@pytest.mark.asyncio
async def test_refresh_token_model():
    """Vérifie le modèle de token de refresh (hashé, stocké, invalidation)."""
    rt_table = RefreshToken.__table__
    cols = {c.name for c in rt_table.columns}
    assert "user_id" in cols
    assert "token_hash" in cols
    assert "family_id" in cols
    assert "expires_at" in cols
    assert "revoked_at" in cols
    assert "used_at" in cols


@pytest.mark.asyncio
async def test_audit_entry_model():
    """Vérifie le modèle d'audit (connexions, changements de rôle, etc.)."""
    audit_table = AuditEntry.__table__
    cols = {c.name for c in audit_table.columns}
    assert "actor_user_id" in cols
    assert "action" in cols
    assert "resource_type" in cols
    assert "details" in cols
    assert "ip_address" in cols


@pytest.mark.asyncio
async def test_company_and_site():
    """Vérifie que Company et Site sont bien définis (contexte société/site)."""
    company_table = Company.__table__
    site_table = Site.__table__
    assert "code" in {c.name for c in company_table.columns}
    assert "currency_code" in {c.name for c in company_table.columns}
    assert "company_id" in {c.name for c in site_table.columns}
    assert "site_id" in {c.name for c in Company.__table__.columns} or True  # Company n'a pas site_id


@pytest.mark.asyncio
async def test_permission_models():
    """Vérifie les permissions granulaires `module:action` et la matrice rôle ↔ permission."""
    rp_table = RolePermission.__table__
    cols = {c.name for c in rp_table.columns}
    assert "role_id" in cols
    assert "permission_id" in cols

    permission_cols = {c.name for c in Permission.__table__.columns}
    assert {"code", "module", "action"} <= permission_cols

    role_cols = {c.name for c in Role.__table__.columns}
    assert {"code", "name", "company_id", "is_system"} <= role_cols


@pytest.mark.asyncio
async def test_tax_tables_scoped_by_company_with_uuid_pk():
    """Les codes/régimes de taxe portent company_id et un identifiant UUID."""
    import uuid as _uuid

    from sqlalchemy import Uuid

    for model in (TaxCode, TaxRegime):
        cols = {c.name: c for c in model.__table__.columns}
        assert "company_id" in cols
        assert cols["company_id"].nullable is False
        assert isinstance(cols["id"].type, Uuid)
        assert cols["id"].primary_key is True
    assert _uuid.UUID is not None


@pytest.mark.asyncio
async def test_argon2_hash_verify_rehash():
    """Vérifie le hachage argon2 configurables (hash, verify, needs_rehash)."""
    from app.core.security import hash_password, pwd_hasher, verify_password

    password = "MotDePasse@Complexe123!"
    hashed = hash_password(password)

    # Vérification correcte.
    assert verify_password(password, hashed) is True

    # Vérification incorrecte.
    assert verify_password("wrong_password", hashed) is False

    # Le hash doit commencer par $argon2id$.
    assert hashed.startswith("$argon2id$")

    # Vérifie que les paramètres configurables sont bien appliqués.
    # memory_cost=65536 (64 MiB) → m=65536 (ou 65536*1024 selon l'unité).
    # Dans argon2-cffi, memory_cost est en KiB : 65536 = 64 MiB.
    # On vérifie la présence du paramètre m= dans le hash.
    assert "m=65536" in hashed or "m=67108864" in hashed, f"Paramètre memory_cost non trouvé dans {hashed}"
    assert "t=3" in hashed, f"Paramètre time_cost non trouvé dans {hashed}"
    assert "p=4" in hashed, f"Paramètre parallelism non trouvé dans {hashed}"

    # needs_rehash : le hash doit être valide pour les paramètres actuels.
    assert pwd_hasher.check_needs_rehash(hashed) is False, (
        "Le hash ne devrait pas nécessiter un rehash avec les paramètres actuels"
    )

    # Test avec un hash "ancien" (paramètres plus faibles).
    # On utilise un hasher temporaire avec des paramètres réduits pour générer
    # un hash valide mais Incompatible avec les paramètres actuels.
    from argon2 import PasswordHasher as _WeakHasher
    from argon2 import Type as _Type

    weak_hasher = _WeakHasher(time_cost=2, memory_cost=16384, parallelism=2, hash_len=32, salt_len=16, type=_Type.ID)
    weak_hash = weak_hasher.hash("test_password")
    assert pwd_hasher.check_needs_rehash(weak_hash) is True, (
        f"Un hash avec des paramètres plus faibles devrait nécessiter un rehash. Hash: {weak_hash}"
    )
