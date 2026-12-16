"""Private connections and revocable app-scoped credentials."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table(
        "plugin_access",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "owner",
            sa.String(64),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("secret_hash", sa.String(64), unique=True),
        sa.Column("expires", sa.BigInteger, nullable=False),
        sa.Column(
            "payload", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False
        ),
    )


def downgrade():
    op.drop_table("plugin_access")
