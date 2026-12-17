"""Marco's hands: the functions the AI is allowed to call.

The AI reads each function's docstring (in English, it understands that best)
to decide which one fits the user's request. Results are returned as short
Mongolian text so the AI can repeat them to the user.
"""

import ast
import base64
import math
import operator
import uuid
from datetime import date, datetime, timedelta
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo

from app.config import settings
from app.google_auth import get_service
from app import mac
from app.web import read_webpage, web_search

TZ = ZoneInfo(settings.timezone)


def _to_local(value: str) -> datetime:
    """'2026-11-21T15:00' -> datetime in Ulaanbaatar time."""
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    return moment.astimezone(TZ)


def _message_raw(to: str, subject: str, body: str) -> str:
    message = MIMEText(body, "plain", "utf-8")
    message["to"] = to
    message["subject"] = subject
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


# ---------------------------------------------------------------- Calendar


def create_calendar_event(
    title: str, start_time: str, duration_minutes: int = 60, description: str = ""
) -> str:
    """Create a new event in the user's Google Calendar.

    Args:
        title: Event title, e.g. "Meeting with teacher Amgalan"
        start_time: Start in ISO format, local time, e.g. "2026-11-21T15:00:00"
        duration_minutes: Length of the event in minutes (default 60)
        description: Optional notes for the event

    Returns:
        Confirmation text
    """
    start = _to_local(start_time)
    end = start + timedelta(minutes=int(duration_minutes or 60))
    event = {
        "summary": title,
        "description": description,
        "start": {"dateTime": start.isoformat(), "timeZone": settings.timezone},
        "end": {"dateTime": end.isoformat(), "timeZone": settings.timezone},
    }
    get_service("calendar", "v3").events().insert(calendarId="primary", body=event).execute()
    return f"Товлогдлоо: «{title}», {start:%Y-%m-%d} {start:%H:%M}-{end:%H:%M}."


def list_calendar_events(day: str, days: int = 1) -> str:
    """List the user's Google Calendar events for a day (or several days).

    Args:
        day: First day in ISO format, e.g. "2026-11-21"
        days: How many days to include, starting from day (default 1)

    Returns:
        The events, one per line
    """
    first = date.fromisoformat(day[:10])
    start = datetime.combine(first, datetime.min.time(), TZ)
    end = start + timedelta(days=max(1, int(days or 1)))
    result = (
        get_service("calendar", "v3")
        .events()
        .list(
            calendarId="primary",
            timeMin=start.isoformat(),
            timeMax=end.isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=20,
        )
        .execute()
    )
    events = result.get("items", [])
    if not events:
        return f"{first} өдрөөс хойш {days} хоногт үйл явдал алга."

    lines = []
    for event in events:
        when = event["start"].get("dateTime") or event["start"].get("date")
        if "T" in when:
            moment = _to_local(when)
            when = f"{moment:%m-%d %H:%M}"
        lines.append(f"{when} — {event.get('summary', '(нэргүй)')}")
    return "\n".join(lines)


# ---------------------------------------------------------------- Contacts


def search_contacts(name: str) -> str:
    """Find people in the user's Google Contacts by name to get their email and phone.

    Args:
        name: Name or part of a name, e.g. "Болд"

    Returns:
        Matching contacts: name | email | phone
    """
    people = get_service("people", "v1").people()
    fields = "names,emailAddresses,phoneNumbers"
    # Google asks for one empty search first to warm up its cache
    people.searchContacts(query="", readMask="names").execute()

    results = people.searchContacts(query=name, readMask=fields).execute().get("results", [])
    if not results and len(name) > 4:
        # Speech recognition may get the end of a name wrong: try the beginning only
        results = people.searchContacts(query=name[:4], readMask=fields).execute().get("results", [])
    if not results:
        return f"«{name}» нэртэй харилцагч олдсонгүй."

    lines = []
    for item in results[:5]:
        person = item["person"]
        full_name = person.get("names", [{}])[0].get("displayName", "?")
        email = person.get("emailAddresses", [{}])[0].get("value", "имэйлгүй")
        phone = person.get("phoneNumbers", [{}])[0].get("value", "утасгүй")
        lines.append(f"{full_name} | {email} | {phone}")
    return "\n".join(lines)


# ---------------------------------------------------------------- Gmail


def draft_email(to: str, subject: str, body: str) -> str:
    """Save an email as a Gmail draft. Nothing is sent.

    Args:
        to: Recipient email address
        subject: Email subject
        body: Email text

    Returns:
        Confirmation text
    """
    get_service("gmail", "v1").users().drafts().create(
        userId="me", body={"message": {"raw": _message_raw(to, subject, body)}}
    ).execute()
    return f"Gmail-д ноорог хадгаллаа: {to} руу, гарчиг «{subject}»."


def send_email(to: str, subject: str, body: str) -> str:
    """Send an email from the user's Gmail. The user must confirm first.

    Args:
        to: Recipient email address (use search_contacts if you only know the name)
        subject: Email subject
        body: Email text

    Returns:
        Confirmation text
    """
    get_service("gmail", "v1").users().messages().send(
        userId="me", body={"raw": _message_raw(to, subject, body)}
    ).execute()
    return f"Имэйл илгээгдлээ: {to} руу, гарчиг «{subject}»."


# ---------------------------------------------------------------- Calculator

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round, "sin": math.sin, "cos": math.cos, "tan": math.tan,
          "log": math.log10, "ln": math.log, "pi": math.pi, "e": math.e}


def _eval(node):
    """Only numbers, + - * / // % ** and the functions above: never runs other code."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("зэрэг хэт том")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and isinstance(_FUNCS.get(node.id), float):
        return _FUNCS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and callable(_FUNCS.get(node.func.id)):
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("зөвхөн тоо болон + - * / ашиглана")


def calculate(expression: str) -> str:
    """Calculate a math expression exactly (never do arithmetic in your head), e.g. "1250000 * 0.15" or "sqrt(144) + 2**10".

    Args:
        expression: Math using numbers, + - * / // % ** ( ) and sqrt, round, abs, sin, cos, log, pi

    Returns:
        The result
    """
    text = expression.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
    try:
        value = _eval(ast.parse(text, mode="eval").body)
    except ZeroDivisionError:
        return "Тэгд хуваах боломжгүй."
    except Exception as error:
        return f"Тооцоолж чадсангүй: {error}"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        value = int(value)
    if isinstance(value, float):
        value = round(value, 10)
    return f"{expression} = {value:,}".replace(",", " ")


# ---------------------------------------------------------------- Registry

TOOLS = {
    tool.__name__: tool
    for tool in [
        create_calendar_event,
        list_calendar_events,
        search_contacts,
        draft_email,
        send_email,
        web_search,  # app/web.py: when something is not in the user's Google account
        read_webpage,
        calculate,
    ]
}

MAC_TOOLS = {tool.__name__: tool for tool in mac.TOOLS}


def tools_for(user_id: uuid.UUID) -> dict:
    """The tools this user's Marco may use: the owner of this Mac also gets app/mac.py."""
    if mac.allowed(user_id):
        return {**TOOLS, **MAC_TOOLS}
    return dict(TOOLS)

# send_email can't be undone: the agent asks first unless the address is trusted (agent.py)
NEEDS_CONFIRMATION = {"send_email"}


def describe(tool: str, args: dict) -> str:
    """Short Mongolian summary shown on the confirm card."""
    if tool == "send_email":
        return f"{args.get('to')} руу «{args.get('subject')}» гарчигтай имэйл илгээх"
    return mac.describe(tool, args) or f"{tool}({args})"
