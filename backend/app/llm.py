"""Marco's brain: Gemma 4, run on this computer by Ollama (ollama serve).

The agent (app/agent.py) only calls chat(). Messages use one simple format here,
_to_ollama turns it into what Ollama wants:

    {"role": "system" | "user", "content": "..."}
    {"role": "assistant", "content": "...", "tool_calls": [ToolCall, ...]}
    {"role": "tool", "content": "...", "tool_name": "...", "tool_call_id": "..."}
"""

import secrets
from dataclasses import dataclass, field

from ollama import Client

from app.config import settings


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMReply:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)


def model_name() -> str:
    return settings.ollama_model


def chat(messages: list[dict], tools: list) -> LLMReply:
    """One LLM round. tools: the Python functions from app/tools.py."""
    return _ollama(messages, tools)


# ---------------------------------------------------------------- Ollama (Gemma on this Mac)

_ollama_client = Client(host=settings.ollama_host)


def _to_ollama(messages: list[dict]) -> list[dict]:
    out = []
    for message in messages:
        if message["role"] == "assistant":
            out.append({
                "role": "assistant",
                "content": message.get("content") or "",
                "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}} for c in message.get("tool_calls") or []],
            })
        elif message["role"] == "tool":
            out.append({"role": "tool", "content": message["content"], "tool_name": message["tool_name"]})
        else:
            out.append({"role": message["role"], "content": message["content"]})
    return out


def _ollama(messages: list[dict], tools: list) -> LLMReply:
    message = _ollama_client.chat(
        model=settings.ollama_model,
        messages=_to_ollama(messages),
        tools=tools,  # Ollama builds the tool schema from the docstrings
        think=False,  # Gemma 4 "thinks" out loud by default: slow for a voice assistant
        options={"temperature": 0.2, "num_ctx": 8192},
    ).message
    calls = [
        ToolCall("call_" + secrets.token_hex(4), c.function.name, dict(c.function.arguments or {}))
        for c in message.tool_calls or []
    ]
    return LLMReply(content=message.content or "", tool_calls=calls)
