"""Caisse : registres, sessions, mouvements et rapports Z.

- `companies.blind_cash_closing` : clôture à l'aveugle (faux par défaut).
- `cash_sessions` : statut `open`, verrou d'unicité `uq_cash_sessions_register_open`,
  commentaire de clôture et utilisateur de fermeture. Trigger d'immuabilité après
  fermeture.
- `cash_movements` : journal append-only (entrées/sorties), trigger et droits réduits.
- `cash_z_reports` : rapport Z figé, un par session, append-only.
- `cash_payments` : encaissements append-only (journal des ventes de la phase 5).

Revision ID: 0004_cash_sessions
Revises: 0003_receivables_append_only
Create Date: 2026-12-11
"""

from alembic import op

APP_ROLE = "casse_app"

revision: str = "0004_cash_sessions"
down_revision: str | None = "0003_receivables_append_only"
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
    op.execute(f'REVOKE UPDATE, DELETE, TRUNCATE ON TABLE {table} FROM "{APP_ROLE}"')
    op.execute(f'GRANT SELECT, INSERT ON TABLE {table} TO "{APP_ROLE}"')


def upgrade() -> None:
    op.execute("ALTER TABLE companies ADD COLUMN blind_cash_closing boolean NOT NULL DEFAULT false")

    op.execute("ALTER TABLE cash_sessions ALTER COLUMN status SET DEFAULT 'open'")
    op.execute("UPDATE cash_sessions SET status = 'open' WHERE status = 'opened'")
    op.execute("ALTER TABLE cash_sessions ADD COLUMN closing_comment varchar(1000)")
    op.execute(
        "ALTER TABLE cash_sessions ADD COLUMN closed_by_id integer "
        "CONSTRAINT fk_cash_sessions_closed_by_id_users REFERENCES users(id)"
    )
    op.execute("CREATE INDEX ix_cash_sessions_closed_by_id ON cash_sessions (closed_by_id)")
    op.execute(
        "CREATE UNIQUE INDEX uq_cash_sessions_register_open ON cash_sessions (cash_register_id) "
        "WHERE status = 'open' AND deleted_at IS NULL"
    )

    # Immuabilité d'une session fermée (et pas de suppression, même par le propriétaire).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION cash_sessions_immutable() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'cash_sessions : suppression interdite';
            END IF;
            IF OLD.status = 'closed' THEN
                RAISE EXCEPTION 'cash_sessions : session fermée immuable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER cash_sessions_immutable BEFORE UPDATE OR DELETE ON cash_sessions "
        "FOR EACH ROW EXECUTE FUNCTION cash_sessions_immutable()"
    )
    op.execute(f'REVOKE DELETE, TRUNCATE ON TABLE cash_sessions FROM "{APP_ROLE}"')
    op.execute(f'GRANT SELECT, INSERT, UPDATE ON TABLE cash_sessions TO "{APP_ROLE}"')

    op.execute(
        """
        CREATE TABLE cash_movements (
            id serial PRIMARY KEY,
            session_id integer NOT NULL REFERENCES cash_sessions(id),
            company_id integer NOT NULL REFERENCES companies(id),
            site_id integer NOT NULL REFERENCES sites(id),
            user_id integer NOT NULL REFERENCES users(id),
            movement_type varchar(10) NOT NULL,
            amount numeric(14, 2) NOT NULL,
            reason varchar(500) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            created_by integer,
            updated_by integer,
            deleted_at timestamptz,
            CONSTRAINT ck_cash_movements_amount_positive CHECK (amount > 0),
            CONSTRAINT ck_cash_movements_type CHECK (movement_type IN ('in', 'out'))
        )
        """
    )
    for column in ("session_id", "company_id", "site_id", "user_id", "created_by", "updated_by", "deleted_at"):
        op.execute(f"CREATE INDEX ix_cash_movements_{column} ON cash_movements ({column})")

    op.execute(
        """
        CREATE TABLE cash_z_reports (
            id serial PRIMARY KEY,
            session_id integer NOT NULL REFERENCES cash_sessions(id),
            company_id integer NOT NULL REFERENCES companies(id),
            site_id integer NOT NULL REFERENCES sites(id),
            cash_register_id integer NOT NULL REFERENCES cash_registers(id),
            cashier_id integer NOT NULL REFERENCES users(id),
            closed_by_id integer NOT NULL REFERENCES users(id),
            number varchar(30) NOT NULL,
            sequence integer NOT NULL,
            opened_at timestamptz NOT NULL,
            closed_at timestamptz NOT NULL,
            opening_balance numeric(14, 2) NOT NULL,
            theoretical_cash numeric(14, 2) NOT NULL,
            counted_cash numeric(14, 2) NOT NULL,
            difference numeric(14, 2) NOT NULL,
            payments_cash numeric(14, 2) NOT NULL DEFAULT 0,
            payments_card numeric(14, 2) NOT NULL DEFAULT 0,
            payments_mobile numeric(14, 2) NOT NULL DEFAULT 0,
            payments_cheque numeric(14, 2) NOT NULL DEFAULT 0,
            payments_credit numeric(14, 2) NOT NULL DEFAULT 0,
            total_in numeric(14, 2) NOT NULL DEFAULT 0,
            total_out numeric(14, 2) NOT NULL DEFAULT 0,
            total_refund numeric(14, 2) NOT NULL DEFAULT 0,
            comment varchar(1000),
            breakdown_json varchar(4000),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            created_by integer,
            updated_by integer,
            deleted_at timestamptz,
            CONSTRAINT uq_cash_z_reports_session UNIQUE (session_id),
            CONSTRAINT uq_cash_z_reports_company_number UNIQUE (company_id, number)
        )
        """
    )
    for column in ("session_id", "company_id", "site_id", "created_by", "updated_by", "deleted_at"):
        op.execute(f"CREATE INDEX ix_cash_z_reports_{column} ON cash_z_reports ({column})")

    for table in ("cash_movements", "cash_z_reports", "cash_payments"):
        _append_only(table)


def downgrade() -> None:
    for table in ("cash_movements", "cash_z_reports", "cash_payments"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_append_only()")
    op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLE cash_payments TO "{APP_ROLE}"')
    op.execute("DROP TABLE cash_z_reports")
    op.execute("DROP TABLE cash_movements")

    op.execute("DROP TRIGGER IF EXISTS cash_sessions_immutable ON cash_sessions")
    op.execute("DROP FUNCTION IF EXISTS cash_sessions_immutable()")
    op.execute("DROP INDEX IF EXISTS uq_cash_sessions_register_open")
    op.execute("DROP INDEX IF EXISTS ix_cash_sessions_closed_by_id")
    op.execute("ALTER TABLE cash_sessions DROP COLUMN closed_by_id")
    op.execute("ALTER TABLE cash_sessions DROP COLUMN closing_comment")
    op.execute("UPDATE cash_sessions SET status = 'opened' WHERE status = 'open'")
    op.execute("ALTER TABLE cash_sessions ALTER COLUMN status SET DEFAULT 'opened'")
    op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLE cash_sessions TO "{APP_ROLE}"')
    op.execute("ALTER TABLE companies DROP COLUMN blind_cash_closing")
