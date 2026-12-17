"""What the admin can do with users: see the list, delete someone, give the admin role.

Make yourself admin (once, from the backend folder, after you have logged in once):
    python -m app.admin you@example.com
Take the role away again:
    python -m app.admin you@example.com --remove
"""

import sys
import uuid

from sqlalchemy import delete, exists, func, select, text, update
from sqlalchemy.exc import DBAPIError

from app.db import engine
from app.models import Conversation, GoogleToken, Profile, RequestLog


def list_users() -> list[dict]:
    conversations = (
        select(func.count()).where(Conversation.user_id == Profile.id).scalar_subquery()
    )
    requests = select(func.count()).where(RequestLog.user_id == Profile.id).scalar_subquery()
    last_active = (
        select(func.max(RequestLog.created_at)).where(RequestLog.user_id == Profile.id).scalar_subquery()
    )
    google = exists().where(GoogleToken.user_id == Profile.id)
    with engine.connect() as connection:
        rows = connection.execute(
            select(
                Profile.id,
                Profile.email,
                Profile.role,
                Profile.created_at,
                google.label("google"),
                conversations.label("conversations"),
                requests.label("requests"),
                last_active.label("last_active"),
            ).order_by(Profile.created_at.desc())
        ).all()
    return [dict(row._mapping) for row in rows]


class CannotDelete(Exception):
    pass


def delete_user(admin_id: uuid.UUID, user_id: uuid.UUID) -> dict:
    """Deletes the login account (auth.users). ON DELETE CASCADE then removes the
    profile, conversations, messages, Google token and request logs."""
    if user_id == admin_id:
        raise CannotDelete("Өөрийгөө устгах боломжгүй")
    with engine.connect() as connection:
        role = connection.execute(
            select(Profile.role).where(Profile.id == user_id)
        ).scalar_one_or_none()
    if role is None:
        raise LookupError("Хэрэглэгч олдсонгүй")
    if role == "admin":
        raise CannotDelete("Админ хэрэглэгчийг устгах боломжгүй. Эхлээд эрхийг нь хасна уу.")

    try:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM auth.users WHERE id = :id"), {"id": user_id})
        return {"deleted": str(user_id), "login_removed": True}
    except DBAPIError:
        # No right to touch auth.users: remove all of Marco's data, the login stays.
        with engine.begin() as connection:
            connection.execute(delete(Profile).where(Profile.id == user_id))
        return {"deleted": str(user_id), "login_removed": False}


def set_role(email: str, role: str) -> bool:
    with engine.begin() as connection:
        changed = connection.execute(
            update(Profile).where(func.lower(Profile.email) == email.lower()).values(role=role)
        ).rowcount
    return changed > 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    email = sys.argv[1]
    role = "user" if "--remove" in sys.argv else "admin"
    if set_role(email, role):
        print(f"{email}: эрх -> {role}")
    else:
        print(f"{email} олдсонгүй. Тэр хэрэглэгч Маркод нэг удаа нэвтэрсэн байх ёстой.")
        sys.exit(1)
