"""Маркогийн хурдны оношилгоо: хариу өгөх хугацаа хаана зарцуулагдаж байгааг хэмжинэ.

1) Хэлний загвар. Ollama хариу бүрдээ хэдэн токен шинээр уншсан (prompt_eval), хэдэн токен
   үүсгэсэн (eval), тус бүрт хэдэн секунд зарцуулснаа буцаадаг. Маркогийн яг ижил систем
   заавар, функцүүд, тохиргоогоор (app/agent.py, app/llm.py) 6 тушаалыг хоёр бүтцээр илгээнэ:
     хуучин - одоогийн цаг системийн зааврын эхэнд (минут тутам өөрчлөгддөг)
     шинэ   - систем заавар өөрчлөгдөхгүй, цаг хэрэглэгчийн мессежийн эхэнд (agent.with_time)
   Бодит хэрэглээнд хүсэлтүүд минутын зайтай ирдэг тул хүсэлт бүрт цагийг 1 минутаар
   урагшлуулна. Функцийн хариуг туршилтын утгаар өгнө: Google-д хандахгүй, calculate-ийг
   жинхэнээр бодно.
2) Өгөгдлийн сан. Supabase-д нэг удаа хандахад хэдэн мс зарцуулдгийг хэмжинэ.

    cd backend
    source .venv/bin/activate
    python speed_test.py

Шаардлага: `ollama serve` ажиллаж байх. 2-3 минут болно. Чимэгэ, Google ашиглахгүй.
"""

import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta

import httpx

from app import agent, llm
from app.config import settings
from app.tools import MAC_TOOLS, TOOLS, TZ, calculate

COMMANDS = [  # latency_test.py-гийн 6 тушаал, яриа танигчийн бичсэн хэлбэрээр
    "Сайн байна уу, чи юу хийж чаддаг вэ?",
    "Өнөөдөр ямар гараг вэ?",
    "Маргааш надад юу байгаа вэ?",
    "Энэ долоо хоногт ямар уулзалтууд байна?",
    "1250-ийн 15 хувь хэд вэ?",
    "348-ыг 27-гоор үржүүлбэл хэд вэ?",
]
CALENDAR = (  # list_calendar_events-ийн оронд өгөх хариу (Google-д хандахгүй)
    "2026-12-19 10:00-11:00 Дипломын хамгаалалтын бэлтгэл\n"
    "2026-12-21 14:00-15:00 Амгалан багштай уулзалт"
)

_last = {}
_chat = llm._ollama_client.chat


def _remember(*args, **kwargs):
    """app/llm.py-г өөрчлөхгүйгээр Ollama-гийн бүтэн хариуг (хугацааны тоонуудтай) хадгална."""
    response = _chat(*args, **kwargs)
    _last["response"] = response
    return response


llm._ollama_client.chat = _remember


# ---------------------------------------------------------------- хоёр бүтэц


def old_messages(system: str, text: str, now: datetime) -> list[dict]:
    """Өмнөх бүтэц: 'Now: ...' мөр системийн зааврын эхэнд байсан."""
    line = f"Now: {now:%Y-%m-%d %H:%M}, {agent.WEEKDAYS[now.weekday()]} гараг. Timezone {settings.timezone}.\n"
    rule = agent.TIME_RULE[agent.TIME_RULE.index("Turn words"):]
    return [
        {"role": "system", "content": system.replace(agent.TIME_RULE, line + rule)},
        {"role": "user", "content": text},
    ]


def new_messages(system: str, text: str, now: datetime) -> list[dict]:
    """Одоогийн бүтэц, app/agent.py-гийн run_agent-тай адил."""
    return [{"role": "system", "content": system}, {"role": "user", "content": agent.with_time(text, now)}]


# ---------------------------------------------------------------- хэлний загвар


def run_tool(name: str, args: dict) -> str:
    """Функцийн хариу: Google, Mac-д хандахгүй, зөвхөн calculate жинхэнээр ажиллана."""
    if name == "calculate":
        try:
            return calculate(**args)
        except Exception as error:
            return f"Алдаа гарлаа: {error}"
    if name == "list_calendar_events":
        return CALENDAR
    return "(туршилт: энэ функцийг ажиллуулаагүй)"


def ask(messages: list[dict], tools: list) -> dict:
    """Нэг хүсэлт, app/agent.py-гийн адил: LLM -> функц -> LLM (хамгийн ихдээ 4 удаа)."""
    out = {"rounds": 0, "first_read": 0, "read": 0, "read_s": 0.0, "made": 0, "made_s": 0.0,
           "seconds": 0.0, "tools": [], "reply": ""}
    for _ in range(4):
        started = time.perf_counter()
        reply = llm.chat(messages, tools)
        out["seconds"] += time.perf_counter() - started
        response = _last["response"]
        read = response.prompt_eval_count or 0
        if not out["rounds"]:
            out["first_read"] = read
        out["rounds"] += 1
        out["read"] += read
        out["read_s"] += (response.prompt_eval_duration or 0) / 1e9
        out["made"] += response.eval_count or 0
        out["made_s"] += (response.eval_duration or 0) / 1e9
        messages.append({"role": "assistant", "content": reply.content, "tool_calls": reply.tool_calls})
        if not reply.tool_calls:
            out["reply"] = reply.content.strip()
            break
        for call in reply.tool_calls:
            out["tools"].append(call.name)
            messages.append({"role": "tool", "content": run_tool(call.name, call.arguments),
                             "tool_name": call.name, "tool_call_id": call.id})
    return out


def run(title: str, build, system: str, tools: list, start: datetime) -> list[dict]:
    print(f"\n{title}")
    results = []
    for i, text in enumerate(COMMANDS):
        result = ask(build(system, text, start + timedelta(minutes=i)), tools)
        results.append(result)
        called = f"  [{', '.join(result['tools'])}]" if result["tools"] else ""
        print(f"  {i + 1}. {text[:28]:28s} уншсан {result['read']:5d} ток {result['read_s']:5.1f} с | "
              f"үүсгэсэн {result['made']:4d} ток {result['made_s']:5.1f} с | нийт {result['seconds']:5.1f} с{called}")
    return results


def summary(old: list[dict], new: list[dict], tool_count: int) -> None:
    prompt = max(old[0]["first_read"], new[0]["first_read"])
    rest_old, rest_new = old[1:], new[1:]  # 1-р хүсэлт хоёр бүтцэд хоёуланд нь бүх зааврыг уншина
    read_old = statistics.fmean(r["read"] for r in rest_old)
    read_new = statistics.fmean(r["read"] for r in rest_new)
    time_old = statistics.fmean(r["seconds"] for r in rest_old)
    time_new = statistics.fmean(r["seconds"] for r in rest_new)
    long_reads = [r for r in old + new if r["read"] >= 500]
    made = sum(r["made"] for r in old + new)
    made_s = sum(r["made_s"] for r in old + new)

    print(f"\nСистем заавар + {tool_count} функцийн тайлбар + тушаал: {prompt} токен")
    if long_reads:
        speed = sum(r["read"] for r in long_reads) / max(sum(r["read_s"] for r in long_reads), 1e-9)
        print(f"Унших хурд {speed:.0f} токен/с: бүх зааврыг уншихад {prompt / speed:.1f} с")
    if made_s:
        print(f"Үүсгэх хурд {made / made_s:.1f} токен/с")
    print(f"\n{'2-6-р хүсэлтийн дундаж':30s}{'Хуучин':>12s}{'Шинэ':>12s}")
    print(f"{'Шинээр уншсан':30s}{read_old:>8.0f} ток{read_new:>8.0f} ток")
    print(f"{'Хэлний загварын хугацаа':30s}{time_old:>10.1f} с{time_new:>10.1f} с")
    if read_new < 0.25 * read_old:
        print(f"\nШинэ бүтэц ажиллаж байна: Gemma өмнө уншсан зааврыг дахин ашиглаж, хэлний загварын хугацаа "
              f"{time_old:.1f} с-ээс {time_new:.1f} с болсон ({time_old / max(time_new, 1e-9):.1f} дахин хурдан).")
    else:
        print("\nШинэ бүтцэд ч Gemma бүх зааврыг дахин уншиж байна (Ollama кэшээ ашигласангүй). "
              "Энэ гаралтыг бүтнээр нь илгээнэ үү.")


# ---------------------------------------------------------------- компьютер, өгөгдлийн сан


def sysctl(name: str) -> str:
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def machine() -> str:
    chip = sysctl("machdep.cpu.brand_string") or platform.processor() or platform.machine()
    memory = sysctl("hw.memsize")
    return chip + (f", {int(memory) / 2**30:.0f} GB RAM" if memory.isdigit() else "")


def model_info() -> str:
    """Ollama-гийн хувилбар, загварын хэмжээ, санах ойд хэр багтсан (GPU %)."""
    base = settings.ollama_host.rstrip("/")
    try:
        with httpx.Client(timeout=10) as client:
            version = client.get(base + "/api/version").json().get("version", "?")
            show = client.post(base + "/api/show", json={"model": settings.ollama_model}).json()
            running = client.get(base + "/api/ps").json().get("models") or []
    except Exception as error:
        return f"(Ollama-гаас мэдээлэл авч чадсангүй: {error})"
    details = show.get("details") or {}
    info = show.get("model_info") or {}

    def find(suffix):
        return next((value for key, value in info.items() if key.endswith(suffix)), None)

    parts = [f"Ollama {version}", f"{settings.ollama_model} ({details.get('parameter_size', '?')}, "
             f"{details.get('quantization_level', '?')})"]
    if find(".expert_count"):
        parts.append(f"MoE: {find('.expert_used_count')}/{find('.expert_count')} эксперт")
    for model in running:
        if settings.ollama_model in (model.get("name"), model.get("model")) and model.get("size"):
            parts.append(f"санах ойд {model['size'] / 2**30:.1f} GB, GPU дээр {model.get('size_vram', 0) / model['size']:.0%}")
            if model.get("context_length"):
                parts.append(f"контекст {model['context_length']}")
    return ", ".join(parts)


def owner_about() -> dict:
    """Mac-ийн эзний «Танилцъя» хариулт (систем зааврын нэг хэсэг). Олдохгүй бол хоосон."""
    try:
        from sqlalchemy import func, select

        from app.about_me import get_about
        from app.db import engine
        from app.models import Profile

        with engine.connect() as connection:
            user_id = connection.execute(
                select(Profile.id).where(func.lower(Profile.email) == settings.mac_owner_email.strip().lower())
            ).scalar_one_or_none()
        return get_about(user_id) if user_id else {}
    except Exception:
        return {}


def database() -> str:
    """Supabase-д нэг удаа хандах хугацаа. app/*.py яг ингэж ханддаг: engine.connect() / engine.begin()."""
    from sqlalchemy import text

    from app.db import engine

    query, read, write = [], [], []
    try:
        for _ in range(6):
            started = time.perf_counter()
            with engine.connect() as connection:
                opened = time.perf_counter()
                connection.execute(text("select 1"))
                query.append(time.perf_counter() - opened)
            read.append(time.perf_counter() - started)
            started = time.perf_counter()
            with engine.begin() as connection:
                connection.execute(text("select 1"))
            write.append(time.perf_counter() - started)
    except Exception as error:
        return f"Өгөгдлийн сан: холбогдож чадсангүй ({error})"
    # эхний удаа шинэ холболт нээдэг тул тооцохгүй
    q, r, w = (statistics.median(values[1:]) * 1000 for values in (query, read, write))
    return (
        f"Өгөгдлийн сан ({engine.url.host or engine.url.drivername}):\n"
        f"  нэг асуулт явж ирэх                    {q:6.0f} мс\n"
        f"  унших хандалт (engine.connect)         {r:6.0f} мс\n"
        f"  бичих хандалт (engine.begin)           {w:6.0f} мс\n"
        f"  Нэг дуут хүсэлт 3 удаа уншиж (яриа, «Танилцъя», Mac эрх), 3 удаа бичдэг (яриа, 2 мессеж):\n"
        f"  ойролцоогоор {(3 * r + 3 * w) / 1000:.1f} с"
    )


def main():
    tools = list(TOOLS.values())
    on_mac = sys.platform == "darwin" and bool(settings.mac_owner_email)
    if on_mac:
        tools += list(MAC_TOOLS.values())
    system = agent.system_prompt(owner_about(), on_mac)
    if agent.TIME_RULE not in system:
        sys.exit("app/agent.py-д TIME_RULE олдсонгүй: шинэчилсэн agent.py-тай ажиллуулна уу.")

    print("Компьютер:", machine())
    print("Загварыг ачаалж байна...")
    try:
        llm.chat([{"role": "user", "content": "Сайн уу"}], [])
    except Exception as error:
        sys.exit(f"Ollama-д холбогдож чадсангүй ({error}). 'ollama serve' ажиллаж байгаа эсэхийг шалгана уу.")
    load = (_last["response"].load_duration or 0) / 1e9
    print("Загвар:", model_info())
    if load > 1:
        print(f"Загварыг санах ойд ачаалахад {load:.1f} с зарцууллаа "
              "(Ollama 5 минут ашиглагдаагүй загварыг санах ойгоос буулгадаг).")

    start = datetime.now(TZ).replace(second=0, microsecond=0)
    old = run("Хуучин бүтэц: цаг системийн зааврын эхэнд", old_messages, system, tools, start)
    new = run("Шинэ бүтэц: цаг хэрэглэгчийн мессежид", new_messages, system, tools, start)
    summary(old, new, len(tools))
    print("\n" + database())


if __name__ == "__main__":
    main()
