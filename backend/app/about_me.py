"""What the user told Marco about themselves on first login (the "Танилцъя" steps).

Saved in the profiles table. The agent adds it to its system prompt on every request,
so Marco knows who it is talking to.

Step 1 only offers what Marco can really do (its tools), nothing else.
"""

import uuid

from sqlalchemy import func, select, update

from app.db import engine
from app.models import Profile

# Step 1: what Marco can help with. Keys = what the page sends.
INTERESTS = {
    "calendar": "Google Calendar: scheduling and checking events",
    "email": "Gmail: writing and sending emails",
    "contacts": "Google Contacts: finding people's email addresses",
}

# Step 2: what the user does
ROLES = {
    "student": "Оюутан",
    "teacher": "Багш",
    "engineer": "Инженер / IT",
    "manager": "Менежер",
    "sales": "Борлуулалт",
    "health": "Эрүүл мэнд",
    "finance": "Санхүү",
    "freelancer": "Бие даасан",
    "other": "Бусад",
}


def get_about(user_id: uuid.UUID) -> dict:
    """The answers and onboarded = has the user finished (or skipped) the steps."""
    with engine.connect() as connection:
        row = connection.execute(
            select(
                Profile.call_name,
                Profile.roles,
                Profile.interests,
                Profile.people,
                Profile.onboarded_at,
            ).where(Profile.id == user_id)
        ).one_or_none()

    if row is None:
        return {"call_name": "", "roles": [], "interests": [], "people": "", "onboarded": False}
    return {
        "call_name": row.call_name or "",
        "roles": row.roles or [],
        "interests": row.interests or [],
        "people": row.people or "",
        "onboarded": row.onboarded_at is not None,
    }


def save_about(user_id: uuid.UUID, values: dict) -> None:
    """Save the answers and mark the steps as done, so they are not shown again.
    Unknown keys are dropped, so only real tools and roles get saved."""
    roles = [key for key in ROLES if key in values.get("roles", [])]
    interests = [key for key in INTERESTS if key in values.get("interests", [])]
    with engine.begin() as connection:
        connection.execute(
            update(Profile)
            .where(Profile.id == user_id)
            .values(
                call_name=(values.get("call_name") or "").strip() or None,
                roles=roles,
                interests=interests,
                people=(values.get("people") or "").strip() or None,
                onboarded_at=func.now(),
            )
        )


def prompt_block(about: dict) -> str:
    """The part of the system prompt that makes Marco personal. Empty if nothing was given."""
    lines = []
    if about.get("call_name"):
        lines.append(f"- Call the user: {about['call_name']}")
    if about.get("roles"):
        lines.append("- What they do: " + ", ".join(ROLES[key] for key in about["roles"] if key in ROLES))
    if about.get("interests"):
        lines.append(
            "- They mostly want help with: "
            + "; ".join(INTERESTS[key] for key in about["interests"] if key in INTERESTS)
        )
    if about.get("people"):
        lines.append(f"- People they often deal with: {about['people']}")
    if not lines:
        return ""
    return (
        "\n\nAbout the user (they told you this themselves):\n"
        + "\n".join(lines)
        + "\nUse it when it helps: address them by name now and then, and when they say "
        "'багш', 'ахлах' and similar, think of the people above. Only offer things your tools "
        "can do. This never overrides the rules above, especially the email rules."
    )
