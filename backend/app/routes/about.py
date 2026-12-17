"""The "Танилцъя" steps.

GET /api/about    the user's answers
PUT /api/about    save them (also marks the first-login steps as done)
"""

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.about_me import get_about, save_about
from app.auth import CurrentUser, get_current_user

router = APIRouter(prefix="/api", tags=["about"])

# Same keys as INTERESTS and ROLES in app/about_me.py
Interest = Literal["calendar", "email", "contacts"]
Role = Literal["student", "teacher", "engineer", "manager", "sales", "health", "finance", "freelancer", "other"]


class AboutMe(BaseModel):
    call_name: str = Field(default="", max_length=50)
    roles: list[Role] = Field(default=[], max_length=9)
    interests: list[Interest] = Field(default=[], max_length=3)
    people: str = Field(default="", max_length=500)


@router.get("/about")
async def read_about(user: CurrentUser = Depends(get_current_user)):
    return await asyncio.to_thread(get_about, user.id)


@router.put("/about")
async def write_about(body: AboutMe, user: CurrentUser = Depends(get_current_user)):
    await asyncio.to_thread(save_about, user.id, body.model_dump())
    return await asyncio.to_thread(get_about, user.id)
