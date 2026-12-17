"""Marco on this Mac: open and close apps, Apple Reminders, volume, the user's Shortcuts.

Only when:
  * the server runs on macOS, and
  * the user is the owner of this computer (MAC_OWNER_EMAIL in .env).
Other people who log in to Marco never get these tools.

Safety:
  * No free shell commands. Each tool runs one fixed AppleScript or command; what the AI
    says (an app name, a reminder title) is passed as an ARGUMENT, never as code.
  * If Marco read a web page in the same request, actions that change something wait
    for the user's "Илгээх/Зөвшөөрөх" button (see app/agent.py), so a web page can't
    make Marco do things on this computer.

The first time, macOS asks "... wants to control Reminders": press OK
(System Settings -> Privacy & Security -> Automation).
"""

import subprocess
import sys
import uuid
from datetime import datetime

from sqlalchemy import select

from app.config import settings
from app.db import engine
from app.models import Profile


def allowed(user_id: uuid.UUID) -> bool:
    """Does this user get the Mac tools?"""
    if sys.platform != "darwin" or not settings.mac_owner_email:
        return False
    with engine.connect() as connection:
        email = connection.execute(select(Profile.email).where(Profile.id == user_id)).scalar_one_or_none()
    return bool(email) and email.strip().lower() == settings.mac_owner_email.strip().lower()


def _applescript(lines: list[str], *args) -> str:
    """Run an AppleScript; args arrive in it as `item N of argv` (text, never code)."""
    command = ["osascript"]
    for line in lines:
        command += ["-e", line]
    result = subprocess.run(command + [str(a) for a in args], capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        error = result.stderr.strip()
        if "-1743" in error or "not allowed" in error.lower():
            raise PermissionError(
                "macOS зөвшөөрөл хэрэгтэй: System Settings → Privacy & Security → Automation "
                "хэсэгт Terminal (эсвэл uvicorn ажиллаж буй програм)-д энэ аппыг зөвшөөрнө үү."
            )
        raise RuntimeError(error[:300])
    return result.stdout.strip()


# ---------------------------------------------------------------- apps


def open_app(name: str) -> str:
    """Open an app on the user's Mac, e.g. "Calculator", "Photo Booth" (the camera), "Calendar", "Reminders", "Notes", "Music", "Safari", "System Settings"; use the app's English name.

    Args:
        name: The app's name in English, e.g. "Calculator"

    Returns:
        Confirmation text
    """
    result = subprocess.run(["open", "-a", name], capture_output=True, text=True, timeout=20)
    if result.returncode != 0:
        return f"«{name}» гэсэн апп энэ компьютер дээр олдсонгүй."
    return f"«{name}» аппыг нээлээ."


def quit_app(name: str) -> str:
    """Close (quit) an app that is open on the user's Mac.

    Args:
        name: The app's name in English, e.g. "Calculator"

    Returns:
        Confirmation text
    """
    _applescript(["on run argv", "tell application (item 1 of argv) to quit", "end run"], name)
    return f"«{name}» аппыг хаалаа."


def set_volume(percent: int) -> str:
    """Set the Mac's sound volume from 0 (silent) to 100 (loudest).

    Args:
        percent: Volume 0-100

    Returns:
        Confirmation text
    """
    level = max(0, min(100, int(percent)))
    _applescript(["on run argv", "set volume output volume ((item 1 of argv) as integer)", "end run"], level)
    return f"Дууны түвшинг {level}% болголоо."


# ---------------------------------------------------------------- Apple Reminders

_CREATE_REMINDER = [
    "on run argv",
    "set theTitle to item 1 of argv",
    "set listName to item 2 of argv",
    "set hasDue to (item 3 of argv) is \"1\"",
    "set d to current date",
    "if hasDue then",
    "set day of d to 1",
    "set year of d to (item 4 of argv) as integer",
    "set month of d to (item 5 of argv) as integer",
    "set day of d to (item 6 of argv) as integer",
    "set time of d to ((item 7 of argv) as integer) * 3600 + ((item 8 of argv) as integer) * 60",
    "end if",
    "tell application \"Reminders\"",
    "if listName is \"\" then",
    "set targetList to default list",
    "else",
    "set targetList to list listName",
    "end if",
    "if hasDue then",
    "tell targetList to make new reminder with properties {name:theTitle, due date:d}",
    "else",
    "tell targetList to make new reminder with properties {name:theTitle}",
    "end if",
    "return name of targetList",
    "end tell",
    "end run",
]


def create_reminder(title: str, due_time: str = "", list_name: str = "") -> str:
    """Add a reminder to Apple Reminders on the user's Mac (it also shows on their iPhone); use this for "сануулга", "надад сануул".

    Args:
        title: What to remember, e.g. "Амгалан багшид дипломоо үзүүлэх"
        due_time: When to remind, ISO local time, e.g. "2026-12-04T15:00:00"; empty = no time
        list_name: Reminders list name; empty = the default list

    Returns:
        Confirmation text
    """
    if due_time:
        moment = datetime.fromisoformat(due_time)
        parts = ["1", moment.year, moment.month, moment.day, moment.hour, moment.minute]
        when = f", {moment:%Y-%m-%d %H:%M}"
    else:
        parts = ["0", 0, 0, 0, 0, 0]
        when = ""
    target = _applescript(_CREATE_REMINDER, title, list_name, *parts)
    return f"Сануулга нэмлээ: «{title}»{when} ({target} жагсаалт)."


_LIST_REMINDERS = [
    "set out to {}",
    "tell application \"Reminders\"",
    "repeat with r in (reminders whose completed is false)",
    "set itemText to name of r",
    "set dd to due date of r",
    "if dd is not missing value then",
    "set itemText to itemText & \" | \" & (year of dd) & \"-\" & ((month of dd) as integer) & \"-\" & (day of dd) & \" \" & (hours of dd) & \":\" & (minutes of dd)",
    "end if",
    "set end of out to itemText",
    "end repeat",
    "end tell",
    "set AppleScript's text item delimiters to linefeed",
    "return out as text",
]


def list_reminders() -> str:
    """List the user's unfinished Apple Reminders with their due times.

    Returns:
        One reminder per line: title | due time
    """
    text = _applescript(_LIST_REMINDERS)
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return "Дуусаагүй сануулга алга."
    return "\n".join(lines[:20]) + (f"\n... нийт {len(lines)}" if len(lines) > 20 else "")


_COMPLETE_REMINDER = [
    "on run argv",
    "set q to item 1 of argv",
    "tell application \"Reminders\"",
    "set found to (reminders whose completed is false and name contains q)",
    "if (count of found) is 0 then return \"\"",
    "set r to item 1 of found",
    "set completed of r to true",
    "return name of r",
    "end tell",
    "end run",
]


def complete_reminder(title: str) -> str:
    """Mark an Apple Reminder as done (checked off).

    Args:
        title: The reminder's title or a part of it

    Returns:
        Confirmation text
    """
    done = _applescript(_COMPLETE_REMINDER, title)
    if not done:
        return f"«{title}» гэсэн дуусаагүй сануулга олдсонгүй."
    return f"«{done}» сануулгыг дууссан гэж тэмдэглэлээ."


# ---------------------------------------------------------------- Shortcuts (any app the user automates)


def list_shortcuts() -> str:
    """List the user's Apple Shortcuts (automations they made in the Shortcuts app), to find one to run.

    Returns:
        Shortcut names, one per line
    """
    result = subprocess.run(["shortcuts", "list"], capture_output=True, text=True, timeout=20)
    names = [line for line in result.stdout.splitlines() if line.strip()]
    return "\n".join(names[:50]) if names else "Shortcuts апп-д shortcut алга."


def run_shortcut(name: str) -> str:
    """Run one of the user's Apple Shortcuts by its exact name (use list_shortcuts first if unsure); Shortcuts can control almost any app.

    Args:
        name: Exact shortcut name, e.g. "Гэр рүүгээ явлаа"

    Returns:
        What the shortcut returned, or a confirmation
    """
    result = subprocess.run(["shortcuts", "run", name], capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        return f"«{name}» shortcut ажилласангүй: {result.stderr.strip()[:200] or 'олдсонгүй'}"
    output = result.stdout.strip()
    return f"«{name}» shortcut ажиллалаа." + (f" Үр дүн: {output[:500]}" if output else "")


# ---------------------------------------------------------------- registry

TOOLS = [open_app, quit_app, set_volume, create_reminder, list_reminders, complete_reminder, list_shortcuts, run_shortcut]

# These change something. After reading a web page in the same request they need the button.
CHANGES = {"open_app", "quit_app", "set_volume", "create_reminder", "complete_reminder", "run_shortcut"}


def describe(tool: str, args: dict) -> str | None:
    """Mongolian text for the confirm card, None if not a Mac tool."""
    texts = {
        "open_app": f"«{args.get('name')}» аппыг нээх",
        "quit_app": f"«{args.get('name')}» аппыг хаах",
        "set_volume": f"Дууны түвшинг {args.get('percent')}% болгох",
        "create_reminder": f"«{args.get('title')}» сануулга нэмэх",
        "complete_reminder": f"«{args.get('title')}» сануулгыг дуусгах",
        "run_shortcut": f"«{args.get('name')}» shortcut ажиллуулах",
    }
    return texts.get(tool)
