"""Хариу өгөх хугацааны хэмжилт (3-р бүлэг, «Хариу өгөх хугацаа» хэсэг).

Ажиллаж буй Марко сервер рүү монгол дуут тушаалуудыг автоматаар илгээж, сервер дээр
хэмжсэн үе шат бүрийн хугацааг (request_logs) цуглуулаад дундаж, 95%-ийн утгыг тооцоолж,
тайланд шууд хуулах LaTeX бэлдэнэ.

    cd backend
    source .venv/bin/activate
    python latency_test.py                # 6 тушаал x 3 = 18 дуут хүсэлт
    python latency_test.py --repeat 5     # илүү олон хэмжилт (30 хүсэлт)
    python latency_test.py --write        # + хуанлид уулзалт товлох тушаал (хуанлид уулзалт үүснэ!)
    python latency_test.py --text         # дуугүй, бичгээр (/api/chat): яриа таних үе шат хэмжигдэхгүй
    python latency_test.py --from-logs    # дахин илгээхгүй: өмнө илгээсэн хүсэлтүүдийн бүртгэлээс тайлан гаргана

Үр дүн: latency_result.csv (хүсэлт бүрийн хугацаа), latency_result.tex (тайланд хуулах хэсэг).

Шаардлага:
  - сервер (uvicorn) болон `ollama serve` ажиллаж байх, Google бүртгэл холбогдсон байх
  - админ эрхтэй бүртгэл: хугацааг /api/admin/requests-ээс уншина
  - интернэт: тушаалын дууг edge-tts (Microsoft-ийн монгол хоолой)-оор үүсгэнэ
Чимэгэ яриа таних, дуу үүсгэх хүсэлт бүр төлбөртэй. Туршилтын явцад үүссэн яриануудыг
төгсгөлд нь устгана. Нууц үг хаана ч хадгалагдахгүй.
"""

import argparse
import asyncio
import csv
import getpass
import math
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOICE = "mn-MN-BataaNeural"  # тушаалыг унших хоолой (edge-tts)

# (ангилал, тушаал). Вэб хайлт, имэйл илгээх тушаал оруулаагүй: ФБШ50 нь вэб хайлтгүй
# хүсэлтэд хамаарах бөгөөд туршилт хэн нэгэн рүү имэйл илгээх ёсгүй.
COMMANDS = [
    ("Энгийн хариу", "Сайн байна уу, чи юу хийж чаддаг вэ?"),
    ("Энгийн хариу", "Өнөөдөр ямар гараг вэ?"),
    ("Хуанли унших", "Маргааш надад юу байгаа вэ?"),
    ("Хуанли унших", "Энэ долоо хоногт ямар уулзалтууд байна?"),
    ("Тооцоолол", "Мянга хоёр зуун тавины арван таван хувь хэд вэ?"),
    ("Тооцоолол", "Гурван зуун дөчин наймыг хорин долоогоор үржүүлбэл хэд вэ?"),
]
WRITE_COMMANDS = [
    ("Хуанлид бичих", "Ирэх баасан гарагт арван цагт туршилтын уулзалт товлоорой"),
]

# (тайлан дахь нэр, request_logs багана, зорилт мс) — 1-р бүлгийн зорилтын хүснэгт
STAGES = [
    ("Яриа таних ($T_{STT}$)", "stt_ms", 1000),
    ("Хэлний загвар ($T_{LLM}$)", "llm_ms", 2000),
    ("Google API ($T_{tool}$)", "tool_ms", 500),
    ("Дуу үүсгэх ($T_{TTS}$)", "tts_ms", 1000),
    ("Бусад (өгөгдлийн сан г.м.)", "other_ms", None),  # нийт хугацаанаас дээрх 4-ийг хассан үлдэгдэл
]
STAGE_WORDS = {
    "stt_ms": "яриа таних алхам",
    "llm_ms": "хэлний загварын алхам",
    "tool_ms": "Google API-ийн дуудлага",
    "tts_ms": "дуу үүсгэх алхам",
    "other_ms": "үе шатуудад ороогүй ажил (өгөгдлийн сантай харилцах г.м.)",
}
SERVER_GOAL_MS = 4500  # 5 с-ээс сүлжээний 0.5 с-ийг хассан
CLIENT_GOAL_MS = 5000  # ФБШ50
GOOGLE_TOOLS = {"create_calendar_event", "list_calendar_events", "search_contacts", "draft_email", "send_email"}
FIELDS = ["category", "command", "heard", "tools", "tool_calls", "client_ms",
          "stt_ms", "llm_ms", "tool_ms", "tts_ms", "other_ms", "total_ms", "ok", "error"]
NOT_ADMIN = (
    "Энэ бүртгэл админ биш тул сервер дээр хэмжсэн хугацааг уншиж чадсангүй.\n"
    "Supabase → SQL Editor дээр дараахыг ажиллуулж админ эрх авна уу:\n"
    "    update profiles set role = 'admin' where email = '{email}';"
)


# ---------------------------------------------------------------- тоо бодох


def mean(values):
    return statistics.fmean(values) if values else None


def p95(values):
    """95-р хувь (nearest-rank): хүсэлтийн 95% нь энэ хугацаанаас хэтрээгүй."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def sec(ms) -> str:
    return "--" if ms is None else f"{ms / 1000:.2f}"


def cell(ms) -> str:
    """Хүснэгтийн нүд: «0.85 с», хэмжээгүй бол «--»."""
    return "--" if ms is None else f"{ms / 1000:.2f} с"


def parse_time(value) -> datetime:
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- сервертэй харилцах


async def synthesize(text: str) -> bytes:
    """Тушаалыг монгол хоолойгоор MP3 болгоно (хөтчийн бичлэгийн оронд)."""
    import edge_tts

    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, VOICE).stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    return bytes(audio)


def login(client, email: str, password: str) -> str:
    """Supabase Auth-аар нэвтэрч access token авна (хөтөч ч яг ингэж нэвтэрдэг)."""
    from app.config import settings

    response = client.post(
        settings.supabase_url.rstrip("/") + "/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": settings.supabase_anon_key},
        json={"email": email, "password": password},
    )
    if response.status_code != 200:
        sys.exit(f"Нэвтэрч чадсангүй ({response.status_code}): {response.text[:200]}")
    return response.json()["access_token"]


def server_rows(rows: list[dict], email: str, since: datetime, kind: str = "voice") -> list[dict]:
    """request_logs-оос энэ бүртгэлийн хүсэлтүүд, илгээсэн дарааллаар."""
    since = since - timedelta(seconds=5)  # сервер, өгөгдлийн сангийн цагийн бага зөрүү
    mine = []
    for row in rows:
        created = parse_time(row["created_at"])
        if row.get("kind") == kind and (row.get("email") or "").lower() == email.lower() and created >= since:
            mine.append((created, row))
    mine.sort(key=lambda item: item[0])
    return [row for _, row in mine]


def read_logs(client, base: str, auth: dict, email: str, since: datetime, kind: str):
    """Сервер дээр хэмжсэн хугацаа. Админ эрхгүй бол None."""
    response = client.get(base + "/api/admin/requests", headers=auth, params={"limit": 500})
    if response.status_code == 403:
        return None
    response.raise_for_status()
    return server_rows(response.json(), email, since, kind)


def match_logs(results: list[dict], logs: list[dict]) -> list[dict | None]:
    """Хүсэлт бүрийн серверийн бүртгэлийг дууссан цагаар нь олно (олдохгүй бол None).

    Сервер хүсэлт дуусах үед мөрөө хадгалдаг (metrics.measure) тул created_at нь хариу бидэнд
    ирэхээс өмнөхөн байна. Ингэж тааруулбал энэ скриптээс бус хүсэлт (жишээ нь нээлттэй
    Марко хуудас ямар нэг дуу сонссон) тооцоонд орохгүй."""
    free = [(parse_time(log["created_at"]), log) for log in logs]
    matched = []
    for row in results:
        best = None
        for i, (created, log) in enumerate(free):
            gap = (row["done_at"] - created).total_seconds()
            fits = -3 <= gap <= 5 and (log.get("total_ms") or 0) <= row["client_ms"] + 500
            if fits and (best is None or abs(gap) < best[1]):
                best = (i, abs(gap))
        matched.append(free.pop(best[0])[1] if best else None)
    return matched


def attach_logs(results: list[dict], logs: list[dict | None]) -> None:
    """Хүсэлт бүрт сервер дээр хэмжсэн хугацааг нь холбоно: logs[i] нь results[i]-ийнх."""
    for row, log in zip(results, logs):
        if log is None:
            row["error"] = row["error"] or "сервер дээрх бүртгэл олдсонгүй"
            row["ok"] = False
            continue
        row.update({key: log.get(key) for key in ("stt_ms", "llm_ms", "tool_ms", "tts_ms", "total_ms")})
        if row["total_ms"] is not None:
            parts = sum(row.get(key) or 0 for key in ("stt_ms", "llm_ms", "tool_ms", "tts_ms"))
            row["other_ms"] = max(0, row["total_ms"] - parts)
        if not row.get("tools"):
            row["tools"] = log.get("tools") or ""
            row["tool_calls"] = len([tool for tool in row["tools"].split(",") if tool])
        if not log.get("ok") and not row["error"]:
            row["error"] = str(log.get("error") or "алдаа")[:150]
        row["ok"] = not row["error"]


def cleanup_window(client, base: str, auth: dict, start: datetime, end: datetime) -> None:
    """--from-logs: туршилтын үеэр үүссэн яриануудыг харуулаад, зөвшөөрвөл устгана."""
    response = client.get(base + "/api/conversations", headers=auth)
    if response.status_code != 200:
        return
    found = [c for c in response.json()
             if start - timedelta(minutes=2) <= parse_time(c["updated_at"]) <= end + timedelta(minutes=2)]
    if not found:
        return
    print(f"\nТуршилтын үеэр ({start.astimezone():%H:%M}–{end.astimezone():%H:%M}) үүссэн {len(found)} яриа:")
    for conversation in found:
        print("  -", conversation["title"])
    if input("Эдгээрийг ярианы түүхээс устгах уу? (y/n): ").strip().lower() == "y":
        for conversation in found:
            client.delete(f"{base}/api/conversations/{conversation['id']}", headers=auth)
        print("Устгалаа.")


# ---------------------------------------------------------------- тайлан


def report(results: list[dict], repeat: int, kinds: int, text_mode: bool = False) -> tuple[str, str]:
    """(LaTeX хэсэг, дэлгэцэнд хэвлэх товчоо)."""
    ok = [r for r in results if r.get("ok") and r.get("total_ms") is not None]
    n = len(ok)
    if not n:
        sys.exit("Амжилттай хүсэлт алга. Сервер, Ollama, Google холболтоо шалгаад дахин ажиллуулна уу.")
    google = [r for r in ok if GOOGLE_TOOLS & set(filter(None, r["tools"].split(",")))]

    stages = []
    for name, column, goal in STAGES:
        pool = google if column == "tool_ms" else ok
        values = [r[column] for r in pool if r.get(column) is not None]
        share = mean([r.get(column) or 0 for r in ok]) / mean([r["total_ms"] for r in ok])
        stages.append((name, column, goal, mean(values), p95(values), share))
    totals = [r["total_ms"] for r in ok]
    clients = [r["client_ms"] for r in ok if r.get("client_ms") is not None]
    total_mean, total_p95 = mean(totals), p95(totals)
    client_mean = mean(clients)
    within_server = sum(t <= SERVER_GOAL_MS for t in totals)
    within_client = sum(c <= CLIENT_GOAL_MS for c in clients)
    biggest = max(stages, key=lambda s: s[5])
    other = next(s for s in stages if s[1] == "other_ms")

    categories = []
    for category in dict.fromkeys(r["category"] for r in ok):
        group = [r for r in ok if r["category"] == category]
        categories.append((
            category, len(group), mean([r["tool_calls"] for r in group]),
            mean([r["llm_ms"] for r in group if r.get("llm_ms") is not None]), mean([r["total_ms"] for r in group]),
        ))
    fastest = min(categories, key=lambda c: c[4])
    slowest = max(categories, key=lambda c: c[4])

    today = date.today()
    when = f"{today.year} оны {today.month}-р сарын {today.day}-нд"
    failed = len(results) - n
    done = (f"Бүх {n} хүсэлт амжилттай дууссан." if not failed
            else f"Нийт {len(results)} хүсэлтийн {n} нь амжилттай дууссан бөгөөд дүнг тэдгээрээр тооцсон.")

    tex = ["\\subsection{Хариу өгөх хугацаа}", ""]
    how = ("бичгээр ажиллаж буй сервер рүү \\texttt{/api/chat} цэгээр" if text_mode
           else "edge-tts-ээр дуу болгож, ажиллаж буй сервер рүү \\texttt{/api/voice} цэгээр")
    tex.append(
        f"Хариу өгөх хугацааг хэмжихийн тулд \\texttt{{latency\\_test.py}} хэрэгсэл {kinds} төрлийн монгол тушаалыг "
        f"{how} тус бүр {repeat} удаа илгээсэн. "
        "Үе шат бүрийн хугацааг сервер \\texttt{time.perf\\_counter()}-оор хэмжиж \\texttt{request\\_logs} хүснэгтэд бүртгэсэн. "
        "Вэб хайлт, имэйл илгээх хүсэлтийг хэмжилтэд оруулаагүй бөгөөд серверийг асаасны дараах эхний хүсэлтийг "
        "загвар ачаалах хугацаа орох тул тооцоогүй. "
        f"Хэмжилтийг {when} сервер ажиллаж буй компьютер дээр хийсэн. {done} "
        "Үр дүнг Хүснэгт \\ref{tab:latency-result}-д үзүүлэв."
    )
    tex += ["", "\\begin{table}[H]", "\\centering",
            f"\\caption{{Хариу өгөх хугацааны хэмжилт ($N = {n}${', бичгийн хүсэлт' if text_mode else ''})}}",
            "\\label{tab:latency-result}",
            "\\begin{tabular}{|L{0.36}|L{0.16}|L{0.16}|L{0.16}|}", "\\hline",
            "\\textbf{Үе шат} & \\textbf{Зорилт} & \\textbf{Дундаж} & \\textbf{95\\%} \\\\ \\hline"]
    for name, column, goal, avg, top, share in stages:
        target = "--" if goal is None else f"$\\leq$ {goal / 1000:.1f} с"
        tex.append(f"{name} & {target} & {cell(avg)} & {cell(top)} \\\\ \\hline")
    tex.append(f"\\textbf{{Нийт (сервер дээр)}} & \\textbf{{$\\leq$ {SERVER_GOAL_MS / 1000:.1f} с}} & "
               f"\\textbf{{{cell(total_mean)}}} & \\textbf{{{cell(total_p95)}}} \\\\ \\hline")
    tex += ["\\end{tabular}", "\\end{table}", ""]

    measured = client_mean if clients else total_mean
    verdict = "хангасан" if measured <= CLIENT_GOAL_MS else "хангаагүй"
    over = (len(clients) - within_client) if clients else sum(t > CLIENT_GOAL_MS for t in totals)
    tail = f" Гэвч {over} хүсэлт 5 секундээс удсан." if over and measured <= CLIENT_GOAL_MS else ""
    if text_mode:
        client_sentence = (
            (f"Бичгийн хүсэлтэд клиентээс хэмжсэн бүтэн хугацаа дунджаар {sec(client_mean)} с байсан. " if clients else "")
            + "Хүсэлтийг бичгээр илгээсэн тул яриа таних үе шат ($T_{STT}$) энэ хэмжилтэд ороогүй бөгөөд "
            "ФБШ50-ыг яриа таних хугацааг багтаасан дуут хүсэлтээр шалгана."
        )
    elif clients:
        client_sentence = (
            f"Сервертэй нэг компьютер дээрээс хэмжсэн бүтэн хугацаа (дуу илгээхээс хариу ирэх хүртэл) дунджаар {sec(client_mean)} с "
            f"байсан тул ФБШ50-ийн 5 секундийн зорилтыг дунджаар {verdict}.{tail}"
        )
    else:
        client_sentence = (
            "Хэмжилтийг сервертэй нэг компьютер дээрээс хийсэн тул сүлжээний хугацаа бага бөгөөд сервер дээрх нийт хугацааг "
            f"ФБШ50-ийн 5 секундийн зорилттой харьцуулахад зорилтыг дунджаар {verdict}.{tail}"
        )
    tex.append(
        f"Google API-ийн хугацааг Google-ийн функц дуудсан {len(google)} хүсэлтээр, бусад үе шатыг амжилттай бүх {n} хүсэлтээр тооцсон. "
        f"Сервер дээрх нийт хугацаа дунджаар {sec(total_mean)} с, хүсэлтийн 95\\%-ийнх нь хугацаа {sec(total_p95)} с-ээс хэтрээгүй "
        f"бөгөөд {within_server}/{n} хүсэлт 4.5 секундийн зорилтод багтсан. "
        f"Хамгийн их хугацааг {STAGE_WORDS[biggest[1]]} эзэлсэн (нийт хугацааны {biggest[5] * 100:.0f}\\%). "
        + (f"Үе шатуудад ороогүй ажил (өгөгдлийн сантай харилцах г.м.) дунджаар {sec(other[3])} с зарцуулсан. "
           if biggest[1] != "other_ms" else "")
        + client_sentence
    )
    tex += ["", "\\begin{table}[H]", "\\centering",
            "\\caption{Хүсэлтийн төрлөөр задалсан дундаж хугацаа}", "\\label{tab:latency-kind}",
            "\\begin{tabular}{|L{0.30}|L{0.10}|L{0.14}|L{0.16}|L{0.16}|}", "\\hline",
            "\\textbf{Төрөл} & \\textbf{Тоо} & \\textbf{Функц} & \\textbf{$T_{LLM}$} & \\textbf{Нийт} \\\\ \\hline"]
    for category, count, calls, llm, total in categories:
        tex.append(f"{category} & {count} & {calls:.1f} & {cell(llm)} & {cell(total)} \\\\ \\hline")
    tex += ["\\end{tabular}", "\\end{table}", ""]
    compare = (f"Хамгийн хурдан нь {fastest[0].lower()} ({sec(fastest[4])} с), "
               f"хамгийн удаан нь {slowest[0].lower()} ({sec(slowest[4])} с) байв." if fastest[0] != slowest[0] else "")
    tex.append(
        "Хүснэгт \\ref{tab:latency-kind}-ийн ``Функц'' багана нь нэг хүсэлтэд дуудагдсан функцийн дундаж тоо юм. " + compare
    )
    tex.append("")

    summary = [f"\nАмжилттай: {n}/{len(results)}   (Google функц дуудсан: {len(google)})",
               f"{'Үе шат':28s}{'Зорилт':>9s}{'Дундаж':>9s}{'95%':>9s}"]
    for name, column, goal, avg, top, share in stages:
        plain = name.split(" (")[0]
        target = f"{goal / 1000:8.1f}с" if goal else f"{'--':>9s}"
        summary.append(f"{plain:28s}{target}{cell(avg):>9s}{cell(top):>9s}   ({share * 100:.0f}%)")
    summary.append(f"{'Нийт (сервер дээр)':28s}{SERVER_GOAL_MS / 1000:8.1f}с{cell(total_mean):>9s}{cell(total_p95):>9s}")
    if clients:
        summary.append(f"{'Бүтэн (клиентээс)':28s}{CLIENT_GOAL_MS / 1000:8.1f}с{cell(client_mean):>9s}{cell(p95(clients)):>9s}")
    summary.append(f"4.5 с-д багтсан (сервер): {within_server}/{n}")
    for category, count, calls, llm, total in categories:
        summary.append(f"  {category:16s} {count:3d} хүсэлт, функц {calls:.1f}, LLM {sec(llm)} с, нийт {sec(total)} с")
    return "\n".join(tex), "\n".join(summary)


def write_csv(results: list[dict]) -> None:
    with open(HERE / "latency_result.csv", "w", newline="", encoding="utf-8-sig") as file:  # Excel-д зөв нээгдэнэ
        writer = csv.DictWriter(file, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)


# ---------------------------------------------------------------- үндсэн хэсэг


def main():
    parser = argparse.ArgumentParser(description="Маркогийн хариу өгөх хугацааг хэмжих")
    parser.add_argument("--repeat", type=int, default=3, help="тушаал бүрийг хэдэн удаа илгээх (анхдагч 3)")
    parser.add_argument("--write", action="store_true", help="хуанлид уулзалт товлох тушаал нэмэх")
    parser.add_argument("--text", action="store_true", help="бичгээр илгээх (/api/chat): яриа таних үе шат хэмжигдэхгүй")
    parser.add_argument("--from-logs", action="store_true",
                        help="дахин илгээхгүй: өмнө илгээсэн сүүлийн хүсэлтүүдийн бүртгэлээс тайлан гаргах")
    parser.add_argument("--url", default="", help="серверийн хаяг (анхдагч: .env-ийн PUBLIC_URL)")
    parser.add_argument("--email", default="", help="админ бүртгэлийн имэйл")
    args = parser.parse_args()

    import httpx

    from app.config import settings

    base = (args.url or settings.public_url).rstrip("/")
    commands = COMMANDS + (WRITE_COMMANDS if args.write else [])
    plan = [(category, text) for _ in range(args.repeat) for category, text in commands]
    kind = "chat" if args.text else "voice"
    email = args.email or input("Админ бүртгэлийн имэйл: ").strip()
    password = getpass.getpass("Нууц үг (бичихэд харагдахгүй): ")

    with httpx.Client(timeout=180) as client:
        try:
            client.get(base + "/health", timeout=10).raise_for_status()
        except Exception as error:
            sys.exit(f"Сервер {base} дээр ажиллахгүй байна ({error}). uvicorn-оо асаагаад дахин оролдоно уу.")
        token = login(client, email, password)
        auth = {"Authorization": f"Bearer {token}"}

        if args.from_logs:
            logs = read_logs(client, base, auth, email, datetime(2000, 1, 1, tzinfo=timezone.utc), kind)
            if logs is None:
                sys.exit(NOT_ADMIN.format(email=email))
            if len(logs) < len(plan):
                sys.exit(f"Бүртгэлд энэ бүртгэлийн {len(logs)} хүсэлт л байна, {len(plan)} хэрэгтэй "
                         "(--repeat, --write, --text-ээ анх ажиллуулсантай ижил өгнө үү).")
            logs = logs[-len(plan):]
            results = [{"category": category, "command": text, "heard": "", "tools": "", "tool_calls": 0,
                        "client_ms": None, "error": ""} for category, text in plan]
            attach_logs(results, logs)
            start, end = parse_time(logs[0]["created_at"]), parse_time(logs[-1]["created_at"])
            print(f"Бүртгэлээс сүүлийн {len(logs)} хүсэлтийг уншлаа "
                  f"({start.astimezone():%m-%d %H:%M}–{end.astimezone():%H:%M}).")
            mismatched = sum(
                (r["category"] == "Тооцоолол") != ("calculate" in r["tools"])
                or (r["category"] == "Хуанли унших") != ("list_calendar_events" in r["tools"])
                for r in results
            )
            if mismatched > len(results) // 4:
                print(f"  ! {mismatched} хүсэлтийн функц тушаалтайгаа таарахгүй байна: туршилтын дараа өөр хүсэлт "
                      "өгсөн байж магадгүй. Тэгвэл туршилтыг дахин ажиллуулна уу.")
            cleanup_window(client, base, auth, start, end)
        else:
            print("Туршилтын үед Маркогийн вэб хуудсыг хаана уу: тэр «Hey Marco» сонсоод хүсэлт илгээвэл хэмжилтэд саад болно.")
            audio = {}
            if args.text:
                print("1/4 Бичгийн горим: дуу үүсгэхгүй.")
            else:
                print("1/4 Тушаалын дууг үүсгэж байна (edge-tts)...")
                try:
                    audio = {text: asyncio.run(synthesize(text)) for _, text in commands}
                except Exception as error:
                    sys.exit(f"edge-tts дуу үүсгэж чадсангүй ({error}). Интернэтээ шалгана уу.")

            print("2/4 Загварыг ачаалж байна (энэ хүсэлтийг тооцохгүй)...")
            created = []
            warm = client.post(base + "/api/chat", headers=auth, json={"text": "Сайн уу"})
            if warm.status_code != 200:
                sys.exit(f"Сервер хариу өгсөнгүй ({warm.status_code}): {warm.text[:200]}")
            created.append(warm.json()["conversation_id"])
            time.sleep(6)  # ачаалах хүсэлтийг хэмжилттэй холихгүйн тулд

            started_at = datetime.now(timezone.utc)
            print(f"3/4 {len(plan)} {'бичгийн' if args.text else 'дуут'} хүсэлт илгээж байна...")
            results, failures = [], 0
            for i, (category, text) in enumerate(plan, 1):
                started = time.perf_counter()
                if args.text:
                    response = client.post(base + "/api/chat", headers=auth, json={"text": text})
                else:
                    response = client.post(
                        base + "/api/voice", headers=auth, files={"audio": ("command.mp3", audio[text], "audio/mpeg")}
                    )
                row = {"category": category, "command": text, "heard": "", "tools": "", "tool_calls": 0,
                       "client_ms": round((time.perf_counter() - started) * 1000),
                       "done_at": datetime.now(timezone.utc), "error": ""}
                if response.status_code == 200:
                    body = response.json()
                    created.append(body["conversation_id"])
                    steps = body.get("steps") or []
                    row.update(heard=body.get("user_text") or "", tools=",".join(s["tool"] for s in steps),
                               tool_calls=len(steps))
                    if not row["heard"]:
                        row["error"] = "яриа танигдсангүй"
                else:
                    row["error"] = f"{response.status_code}: {response.text[:150]}"
                results.append(row)
                print(f"  {i:2d}/{len(plan)}  {row['client_ms'] / 1000:5.2f} с  {category:14s} "
                      f"«{row['heard'] or text}»  {row['tools'] or row['error']}")
                failures = failures + 1 if row["error"] else 0
                if row["error"] and (i == 1 or failures >= 3):
                    print("  ! Хүсэлт амжилтгүй боллоо, хэмжилтийг зогсоолоо. Дээрх алдааг засаад дахин ажиллуулна уу.")
                    if "chimege" in row["error"].lower() and not args.text:
                        print("    Чимэгэ яриа таних ажиллахгүй байна. Яриа танихгүйгээр хэмжих бол: python latency_test.py --text")
                    break
                time.sleep(1)

            print("4/4 Сервер дээр хэмжсэн хугацааг уншиж байна...")
            time.sleep(2)
            logs = read_logs(client, base, auth, email, started_at, kind)
            for conversation_id in created:  # туршилтын яриануудыг цэвэрлэнэ
                client.delete(f"{base}/api/conversations/{conversation_id}", headers=auth)
            if logs is None:
                write_csv(results)
                print("\n" + NOT_ADMIN.format(email=email))
                print("Хүсэлтүүд серверт бүртгэгдсэн тул дахин илгээх шаардлагагүй. Эрх авсны дараа:\n"
                      "    python latency_test.py --from-logs")
                return
            matched = match_logs(results, logs)
            outside = len(logs) - sum(log is not None for log in matched)
            if outside:
                print(f"  ! Туршилтын үеэр энэ бүртгэлээр өөр {outside} хүсэлт ирсэн (нээлттэй Марко хуудас "
                      "байж магадгүй). Тэдгээрийг тооцоонд оруулсангүй.")
            attach_logs(results, matched)

    write_csv(results)
    tex, summary = report(results, args.repeat, len(commands), args.text)
    (HERE / "latency_result.tex").write_text(tex, encoding="utf-8")
    print(summary)
    print("\nХадгаллаа: backend/latency_result.csv (хүсэлт бүр), backend/latency_result.tex (тайланд хуулах хэсэг)")


if __name__ == "__main__":
    main()
