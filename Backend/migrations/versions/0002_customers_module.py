"""Module clients : fiscalité par identifiant, conditions de paiement, client de passage.

- `tax_regime_id` / `tax_code_id` : FK UUID vers les tables de taxes de la société
  (remplace le libellé `tax_regime_code`).
- `rccm`, `contact_name`, `payment_terms`, `payment_terms_days`, `external_id`.
- `is_passage` : protège le client générique « Client de passage ».
- Suppression de `outstanding_balance` : le solde est calculé depuis le journal.

Revision ID: 0002_customers
Revises: 0001_initial
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

APP_ROLE = "casse_app"

revision: str = "0002_customers"
down_revision: str | None = "0001_initial"
branch_labels: list[str] | None = None
depends_on: list[str] | None = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("contact_name", sa.String(length=200), nullable=True))
    op.add_column("customers", sa.Column("rccm", sa.String(length=50), nullable=True))
    op.add_column("customers", sa.Column("tax_code_id", sa.Uuid(), nullable=True))
    op.add_column("customers", sa.Column("tax_regime_id", sa.Uuid(), nullable=True))
    op.add_column("customers", sa.Column("payment_terms", sa.String(length=50), nullable=True))
    op.add_column(
        "customers",
        sa.Column("payment_terms_days", sa.Integer(), server_default=sa.text("30"), nullable=False),
    )
    op.add_column("customers", sa.Column("external_id", sa.String(length=50), nullable=True))
    op.add_column(
        "customers",
        sa.Column("is_passage", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_foreign_key(op.f("fk_customers_tax_code_id_tax_codes"), "customers", "tax_codes", ["tax_code_id"], ["id"])
    op.create_foreign_key(
        op.f("fk_customers_tax_regime_id_tax_regimes"),
        "customers",
        "tax_regimes",
        ["tax_regime_id"],
        ["id"],
    )
    op.create_index(op.f("ix_customers_external_id"), "customers", ["external_id"], unique=False)
    op.create_index(op.f("ix_customers_tax_code_id"), "customers", ["tax_code_id"], unique=False)
    op.create_index(op.f("ix_customers_tax_regime_id"), "customers", ["tax_regime_id"], unique=False)

    op.drop_column("customers", "tax_regime_code")
    op.drop_column("customers", "outstanding_balance")

    # Le rôle applicatif garde les mêmes droits sur la table modifiée.
    op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE customers TO "{APP_ROLE}"')


def downgrade() -> None:
    op.add_column(
        "customers",
        sa.Column("outstanding_balance", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False),
    )
    op.add_column("customers", sa.Column("tax_regime_code", sa.String(length=20), nullable=True))

    op.drop_index(op.f("ix_customers_tax_regime_id"), table_name="customers")
    op.drop_index(op.f("ix_customers_tax_code_id"), table_name="customers")
    op.drop_index(op.f("ix_customers_external_id"), table_name="customers")
    op.drop_constraint(op.f("fk_customers_tax_regime_id_tax_regimes"), "customers", type_="foreignkey")
    op.drop_constraint(op.f("fk_customers_tax_code_id_tax_codes"), "customers", type_="foreignkey")
    op.drop_column("customers", "is_passage")
    op.drop_column("customers", "external_id")
    op.drop_column("customers", "payment_terms_days")
    op.drop_column("customers", "payment_terms")
    op.drop_column("customers", "tax_regime_id")
    op.drop_column("customers", "tax_code_id")
    op.drop_column("customers", "rccm")
    op.drop_column("customers", "contact_name")
