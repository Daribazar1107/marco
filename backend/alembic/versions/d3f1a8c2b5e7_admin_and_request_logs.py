"""admin role and request logs

Revision ID: d3f1a8c2b5e7
Revises: b7e2a91c4d10
Create Date: 2026-11-23 07:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d3f1a8c2b5e7"
down_revision: Union[str, Sequence[str], None] = "b7e2a91c4d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Only two roles (admin, user) and a timing row for every request."""
    op.execute("UPDATE public.profiles SET role = 'user' WHERE role NOT IN ('admin', 'user')")
    op.create_check_constraint("profiles_role_check", "profiles", "role IN ('admin', 'user')")

    op.create_table(
        "request_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("user_text", sa.Text(), server_default="", nullable=False),
        sa.Column("tools", sa.String(length=300), server_default="", nullable=False),
        sa.Column("stt_ms", sa.Integer(), nullable=True),
        sa.Column("llm_ms", sa.Integer(), nullable=True),
        sa.Column("tool_ms", sa.Integer(), nullable=True),
        sa.Column("tts_ms", sa.Integer(), nullable=True),
        sa.Column("total_ms", sa.Integer(), nullable=False),
        sa.Column("ok", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kind IN ('voice', 'chat', 'confirm')", name="request_logs_kind_check"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_request_logs_user_id"), "request_logs", ["user_id"], unique=False)
    op.create_index(op.f("ix_request_logs_created_at"), "request_logs", ["created_at"], unique=False)
    # Same rule as the other tables: RLS on, no policies -> only the backend can read it
    op.execute("ALTER TABLE public.request_logs ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_request_logs_created_at"), table_name="request_logs")
    op.drop_index(op.f("ix_request_logs_user_id"), table_name="request_logs")
    op.drop_table("request_logs")
    op.drop_constraint("profiles_role_check", "profiles", type_="check")
