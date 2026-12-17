"""How long does Marco take? Every request saves one row in request_logs.

    with measure(user.id, "voice") as timing:
        timing.stt_ms = ...          # filled in step by step
    -> row: kind, tools, stt_ms, llm_ms, tool_ms, tts_ms, total_ms, ok, error

The admin page shows averages, and the CSV export is used in the test chapter
(Хүснэгт: хариу өгөх хугацааны зорилт, T_total <= 5 s).
"""

import csv
import io
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, insert, select, text

from app.config import settings
from app.db import engine
from app.models import Profile, RequestLog
from app.tools import TZ

# Goals from chapter 1 (Хүснэгт 1.2), in milliseconds. T_net is not measured on the server.
TARGETS_MS = {"stt": 1000, "llm": 2000, "tool": 500, "tts": 1000, "total": 5000}


def since(start: float) -> int:
    """Milliseconds from a time.perf_counter() value until now."""
    return round((time.perf_counter() - start) * 1000)


@dataclass
class Timing:
    kind: str
    started: float = field(default_factory=time.perf_counter)
    user_text: str = ""
    tools: list[str] = field(default_factory=list)
    stt_ms: int | None = None
    llm_ms: int | None = None
    tool_ms: int | None = None
    tts_ms: int | None = None
    error: str | None = None


def save(user_id: uuid.UUID, timing: Timing) -> None:
    """Never breaks the request: if logging fails, the user still gets the answer."""
    try:
        with engine.begin() as connection:
            connection.execute(
                insert(RequestLog).values(
                    user_id=user_id,
                    kind=timing.kind,
                    user_text=timing.user_text[:1000],
                    tools=",".join(timing.tools)[:300],
                    stt_ms=timing.stt_ms,
                    llm_ms=timing.llm_ms,
                    tool_ms=timing.tool_ms,
                    tts_ms=timing.tts_ms,
                    total_ms=since(timing.started),
                    ok=timing.error is None,
                    error=timing.error[:500] if timing.error else None,
                )
            )
    except Exception as error:
        print(f"[metrics] could not save request log: {error}")


@contextmanager
def measure(user_id: uuid.UUID, kind: str):
    timing = Timing(kind)
    try:
        yield timing
    except Exception as error:
        timing.error = str(getattr(error, "detail", "") or error)
        raise
    finally:
        save(user_id, timing)


# ---------------------------------------------------------------- Admin page


def _since_days(days: int) -> datetime:
    """Start of the period: today 00:00 in Ulaanbaatar, minus (days - 1) days."""
    today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=days - 1)


def stats(days: int) -> dict:
    start = _since_days(days)
    period = RequestLog.created_at >= start
    ok = RequestLog.ok.is_(True)
    local_day = func.date(func.timezone(settings.timezone, RequestLog.created_at))

    def avg(column):
        return func.round(func.avg(column))

    with engine.connect() as connection:
        users = connection.execute(
            select(
                func.count(),
                func.count().filter(Profile.created_at >= start),
            ).select_from(Profile)
        ).one()
        google = connection.execute(text("SELECT count(*) FROM google_tokens")).scalar_one()

        totals = connection.execute(
            select(
                func.count(),
                func.count().filter(RequestLog.ok.is_(False)),
                func.count().filter(RequestLog.kind == "voice"),
                func.count().filter(RequestLog.kind == "chat"),
                func.count().filter(RequestLog.kind == "confirm"),
            ).where(period)
        ).one()

        # Averages only over successful voice and chat requests: confirm has no LLM step
        timing = connection.execute(
            select(
                avg(RequestLog.stt_ms),
                avg(RequestLog.llm_ms),
                avg(RequestLog.tool_ms),
                avg(RequestLog.tts_ms),
                avg(RequestLog.total_ms),
                func.percentile_cont(0.95).within_group(RequestLog.total_ms),
                func.count().filter(RequestLog.total_ms <= TARGETS_MS["total"]),
                func.count(),
            ).where(period, ok, RequestLog.kind.in_(["voice", "chat"]))
        ).one()

        daily = connection.execute(
            select(local_day.label("day"), func.count(), func.count().filter(RequestLog.ok.is_(False)))
            .where(period)
            .group_by("day")
            .order_by("day")
        ).all()

        tool = func.unnest(func.string_to_array(RequestLog.tools, ",")).label("tool")
        tool_rows = connection.execute(
            select(tool, func.count()).where(period, RequestLog.tools != "").group_by("tool")
        ).all()

    by_day = {row.day: (row[1], row[2]) for row in daily}
    days_list = []
    for i in range(days):
        day = (start + timedelta(days=i)).date()
        count, errors = by_day.get(day, (0, 0))
        days_list.append({"day": day.isoformat(), "requests": count, "errors": errors})

    measured = timing[7]
    return {
        "days": days,
        "users": {"total": users[0], "new": users[1], "google": google},
        "requests": {
            "total": totals[0],
            "errors": totals[1],
            "voice": totals[2],
            "chat": totals[3],
            "confirm": totals[4],
        },
        "timing_ms": {
            "stt": _int(timing[0]),
            "llm": _int(timing[1]),
            "tool": _int(timing[2]),
            "tts": _int(timing[3]),
            "total": _int(timing[4]),
            "total_p95": _int(timing[5]),
            "within_target": timing[6],
            "measured": measured,
        },
        "targets_ms": TARGETS_MS,
        "daily": days_list,
        "tools": sorted(
            ({"tool": name, "count": count} for name, count in tool_rows),
            key=lambda row: -row["count"],
        ),
    }


def _int(value) -> int | None:
    return None if value is None else int(value)


def recent(limit: int = 50) -> list[dict]:
    """Newest requests for the admin table. No user text here: admins see numbers only."""
    with engine.connect() as connection:
        rows = connection.execute(
            select(
                RequestLog.id,
                RequestLog.created_at,
                Profile.email,
                RequestLog.kind,
                RequestLog.tools,
                RequestLog.stt_ms,
                RequestLog.llm_ms,
                RequestLog.tool_ms,
                RequestLog.tts_ms,
                RequestLog.total_ms,
                RequestLog.ok,
                RequestLog.error,
            )
            .join(Profile, Profile.id == RequestLog.user_id)
            .order_by(RequestLog.created_at.desc(), RequestLog.id.desc())
            .limit(limit)
        ).all()
    return [dict(row._mapping) for row in rows]


CSV_COLUMNS = ["created_at", "email", "kind", "tools", "stt_ms", "llm_ms", "tool_ms", "tts_ms", "total_ms", "ok", "error"]


def csv_export(only_user: uuid.UUID | None = None) -> str:
    """All requests as CSV for Excel. Recognised text is included only for your own
    requests (only_user): other people's words stay private even from the admin."""
    columns = CSV_COLUMNS[:3] + (["user_text"] if only_user else []) + CSV_COLUMNS[3:]
    query = (
        select(RequestLog.__table__, Profile.email)
        .join(Profile, Profile.id == RequestLog.user_id)
        .order_by(RequestLog.id)
    )
    if only_user:
        query = query.where(RequestLog.user_id == only_user)

    out = io.StringIO()
    out.write("﻿")  # BOM: Excel then reads Cyrillic correctly
    writer = csv.writer(out)
    writer.writerow(columns)
    with engine.connect() as connection:
        for log in connection.execute(query):
            row = {
                "created_at": log.created_at.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"),
                "email": log.email,
                "kind": log.kind,
                "user_text": log.user_text,
                "tools": log.tools,
                "stt_ms": log.stt_ms,
                "llm_ms": log.llm_ms,
                "tool_ms": log.tool_ms,
                "tts_ms": log.tts_ms,
                "total_ms": log.total_ms,
                "ok": int(log.ok),
                "error": log.error or "",
            }
            writer.writerow(["" if row[c] is None else row[c] for c in columns])
    return out.getvalue()
