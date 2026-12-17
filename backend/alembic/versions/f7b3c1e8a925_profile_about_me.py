"""profile: answers from the first-login steps

Revision ID: f7b3c1e8a925
Revises: e5a2c7d9f134
Create Date: 2026-12-02 22:40:00

Marco asks a few questions on first login and keeps the answers in profiles:
what to help with (interests), what the user does (roles), name and people.
onboarded_at is empty until the user finishes (or skips) the steps.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "f7b3c1e8a925"
down_revision: Union[str, Sequence[str], None] = "e5a2c7d9f134"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("profiles", sa.Column("call_name", sa.String(length=50), nullable=True))
    op.add_column("profiles", sa.Column("roles", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("profiles", sa.Column("interests", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("profiles", sa.Column("people", sa.Text(), nullable=True))
    op.add_column("profiles", sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "onboarded_at")
    op.drop_column("profiles", "people")
    op.drop_column("profiles", "interests")
    op.drop_column("profiles", "roles")
    op.drop_column("profiles", "call_name")
