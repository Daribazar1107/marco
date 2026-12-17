import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    String,
    Table,
    Text,
    Uuid,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# Supabase keeps login accounts in its own table: auth.users.
# We only point to it. Alembic will never create or change it.
auth_users = Table(
    "users",
    Base.metadata,
    Column("id", Uuid, primary_key=True),
    schema="auth",
)


ROLES = ("admin", "user")


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (CheckConstraint("role IN ('admin', 'user')", name="profiles_role_check"),)

    id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth.users.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), server_default="user")
    # Answers from the first-login form ("Танилцъя"). See app/about_me.py
    call_name: Mapped[str | None] = mapped_column(String(50))
    roles: Mapped[list | None] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))  # ["student", ...]
    interests: Mapped[list | None] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))  # ["calendar", ...]
    people: Mapped[str | None] = mapped_column(Text)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("sender IN ('user', 'assistant')", name="messages_sender_check"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    sender: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class GoogleToken(Base):
    """One row per user: the Google login Marco uses for Calendar, Gmail and Contacts.
    Only the backend reads it (RLS is on and there are no policies)."""

    __tablename__ = "google_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    token: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RequestLog(Base):
    """One row per request to Marco: what kind it was and how long each step took.
    The admin page reads it, and the test chapter uses its CSV export.
        T_total = T_STT + T_LLM + T_tool + T_TTS (+ time spent on the network)"""

    __tablename__ = "request_logs"
    __table_args__ = (
        CheckConstraint("kind IN ('voice', 'chat', 'confirm')", name="request_logs_kind_check"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    user_text: Mapped[str] = mapped_column(Text, server_default="")
    tools: Mapped[str] = mapped_column(String(300), server_default="")  # "search_contacts,send_email"
    stt_ms: Mapped[int | None]
    llm_ms: Mapped[int | None]
    tool_ms: Mapped[int | None]
    tts_ms: Mapped[int | None]
    total_ms: Mapped[int]
    ok: Mapped[bool] = mapped_column(server_default=true())
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
