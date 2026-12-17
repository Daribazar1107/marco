"""Admin page API. Every /api/admin route needs profiles.role = 'admin'.

GET    /api/me                      who am I (the chat page shows the admin link)
GET    /api/admin/stats?days=7      users, requests, average times, tools
GET    /api/admin/users             user list
DELETE /api/admin/users/{id}        delete a user and all their data
GET    /api/admin/requests          newest requests (numbers only, no text)
GET    /api/admin/requests.csv      CSV for Excel; ?mine=true adds the recognised text of your own requests
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app import admin, metrics
from app.about_me import get_about
from app.auth import CurrentUser, get_current_user, get_role, require_admin

router = APIRouter(prefix="/api", tags=["admin"])


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user)):
    about = get_about(user.id)
    return {
        "id": str(user.id),
        "email": user.email,
        "role": get_role(user.id),
        "call_name": about["call_name"],
        "interests": about["interests"],  # the home screen shows matching example commands
        "onboarded": about["onboarded"],  # False -> the page shows the "Танилцъя" steps
    }


@router.get("/admin/stats")
def stats(days: int = Query(default=7, ge=1, le=90), _: CurrentUser = Depends(require_admin)):
    return metrics.stats(days)


@router.get("/admin/users")
def users(_: CurrentUser = Depends(require_admin)):
    return admin.list_users()


@router.delete("/admin/users/{user_id}")
def delete_user(user_id: uuid.UUID, user: CurrentUser = Depends(require_admin)):
    try:
        return admin.delete_user(user.id, user_id)
    except admin.CannotDelete as error:
        raise HTTPException(400, str(error))
    except LookupError as error:
        raise HTTPException(404, str(error))


@router.get("/admin/requests")
def requests(limit: int = Query(default=50, ge=1, le=500), _: CurrentUser = Depends(require_admin)):
    return metrics.recent(limit)


@router.get("/admin/requests.csv")
def requests_csv(mine: bool = False, user: CurrentUser = Depends(require_admin)):
    body = metrics.csv_export(user.id if mine else None)
    name = "marco_my_requests.csv" if mine else "marco_requests.csv"
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
