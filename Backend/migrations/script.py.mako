# ${message}
#
# Revision ID: ${up_revision}
# Revises: ${down_revision}
# Create Date: ${create_date}
#

import sqlalchemy as sa
from alembic import op

from app.core.database import Base

revision: str = ${repr(up_revision)}
down_revision: str | None = ${repr(down_revision)}
branch_labels: list[str] | None = ${repr(branch_labels)}
depends_on: list[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades}


def downgrade() -> None:
    ${downgrades}