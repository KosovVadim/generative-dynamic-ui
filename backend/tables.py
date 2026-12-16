"""SQLAlchemy Core schema. JSONB on PostgreSQL, JSON in local SQLite."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData()
document = sa.JSON().with_variant(JSONB(), "postgresql")


def identifier():
    return sa.Column("id", sa.String(64), primary_key=True)


def owner():
    return sa.Column(
        "owner", sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )


def revision():
    return sa.Column("revision", sa.Integer, nullable=False)


profiles = sa.Table(
    "profiles", metadata, identifier(), sa.Column("expires", sa.BigInteger, nullable=False)
)
chats = sa.Table(
    "chats",
    metadata,
    identifier(),
    owner(),
    revision(),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("updated", sa.BigInteger, nullable=False),
    sa.Column("canvas", document, nullable=False),
)
messages = sa.Table(
    "messages",
    metadata,
    identifier(),
    sa.Column("chat_id", sa.ForeignKey("chats.id", ondelete="CASCADE"), nullable=False, index=True),
    revision(),
    sa.Column("request_id", sa.String(64), nullable=False),
    sa.Column("content", document, nullable=False),
    sa.UniqueConstraint("chat_id", "request_id"),
)
memory = sa.Table(
    "memory",
    metadata,
    identifier(),
    owner(),
    revision(),
    sa.Column("value", sa.Text, nullable=False),
    sa.Column("category", sa.String(64), nullable=False),
)
actions = sa.Table(
    "actions",
    metadata,
    identifier(),
    owner(),
    revision(),
    sa.Column("kind", sa.String(32), nullable=False),
    sa.Column("target", sa.String(64), nullable=False),
    sa.Column("payload", document, nullable=False),
    sa.Column("expires", sa.BigInteger, nullable=False, index=True),
    sa.Column("status", sa.String(16), nullable=False),
)

plugin_access = sa.Table(
    "plugin_access",
    metadata,
    identifier(),
    owner(),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("secret_hash", sa.String(64), unique=True),
    sa.Column("expires", sa.BigInteger, nullable=False),
    sa.Column("payload", document, nullable=False),
)
