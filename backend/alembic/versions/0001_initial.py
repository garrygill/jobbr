"""Initial schema.

Revision ID: 0001
Revises:
Create Date: 2026-12-03

The baseline creates every table from the model metadata as it stood at 0.1.0 and, on PostgreSQL,
enables pgvector first. Later revisions are ordinary incremental migrations
(`alembic revision --autogenerate -m "..."`).
"""
from alembic import op

from jobbr import models  # noqa: F401
from jobbr.db import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind)


def downgrade():
    Base.metadata.drop_all(op.get_bind())
