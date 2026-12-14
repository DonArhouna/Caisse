"""Journal des créances append-only : pas d'UPDATE ni de DELETE pour casse_app.

Tables du journal : `invoice_payments`, `customer_credit_notes`, `customer_deposits`.
Un trigger bloque toute modification ou suppression, y compris pour le
propriétaire. Le rôle applicatif perd UPDATE/DELETE et garde SELECT/INSERT.
Les corrections se font par écriture inverse (avoir, remboursement, paiement négatif).

Revision ID: 0003_receivables_append_only
Revises: 0002_customers
Create Date: 2026-12-11
"""

from alembic import op

APP_ROLE = "casse_app"
JOURNAL_TABLES = ("invoice_payments", "customer_credit_notes", "customer_deposits")

revision: str = "0003_receivables_append_only"
down_revision: str | None = "0002_customers"
branch_labels: list[str] | None = None
depends_on: list[str] | None = None


def _append_only(table: str) -> None:
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {table}_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% est un journal append-only : % est interdit',
                TG_TABLE_NAME, TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
        f"FOR EACH ROW EXECUTE FUNCTION {table}_append_only()"
    )
    op.execute(f'REVOKE UPDATE, DELETE ON TABLE {table} FROM "{APP_ROLE}"')
    op.execute(f'GRANT SELECT, INSERT ON TABLE {table} TO "{APP_ROLE}"')


def upgrade() -> None:
    for table in JOURNAL_TABLES:
        _append_only(table)


def downgrade() -> None:
    for table in JOURNAL_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_append_only()")
        op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO "{APP_ROLE}"')
