from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from app.core import tools as tools_mod
from app.core.config import get_settings

MAX_TOOL_ITERS = 8


def get_client() -> AsyncOpenAI:
    s = get_settings()
    kw: dict[str, Any] = {"api_key": s.openai_api_key or "missing-key"}
    if s.openai_base_url:
        kw["base_url"] = s.openai_base_url
    return AsyncOpenAI(**kw)


def with_system_prompt(messages: list[dict[str, Any]], system_prompt: str | None) -> list[dict[str, Any]]:
    if not system_prompt:
        return messages
    return [{"role": "system", "content": system_prompt}, *messages]


async def chat_completion(
    messages: list[dict[str, Any]],
    *,
    model: str,
    temperature: float,
    use_tools: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Non-streaming completion with tool loop. Returns (final_assistant_message, full_messages)."""
    client = get_client()
    api_messages: list[dict[str, Any]] = [dict(m) for m in messages]
    tool_list = tools_mod.tool_definitions() if use_tools else None

    for _ in range(MAX_TOOL_ITERS):
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": api_messages,
            "temperature": temperature,
        }
        if tool_list is not None:
            kwargs["tools"] = tool_list
        resp = await client.chat.completions.create(**kwargs)
        choice = resp.choices[0]
        msg = choice.message
        assistant_dict = assistant_to_dict(msg)
        api_messages.append(assistant_dict)

        if choice.finish_reason == "tool_calls" and msg.tool_calls:
            for tc in msg.tool_calls:
                out = tools_mod.execute_tool(tc.function.name, tc.function.arguments or "{}")
                api_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": out,
                    }
                )
            continue

        return assistant_dict, api_messages

    raise RuntimeError("Tool loop exceeded maximum iterations")


def assistant_to_dict(msg: Any) -> dict[str, Any]:
    d: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        d["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments or "{}",
                },
            }
            for tc in msg.tool_calls
        ]
    return d


async def chat_completion_stream(
    messages: list[dict[str, Any]],
    *,
    model: str,
    temperature: float,
    use_tools: bool,
) -> AsyncIterator[dict[str, Any]]:
    """Yields {type:'delta', text} chunks, then {type:'done', message, api_messages} or {type:'error', message}."""
    client = get_client()
    api_messages: list[dict[str, Any]] = [dict(m) for m in messages]
    tool_list = tools_mod.tool_definitions() if use_tools else None

    try:
        for _ in range(MAX_TOOL_ITERS):
            skwargs: dict[str, Any] = {
                "model": model,
                "messages": api_messages,
                "temperature": temperature,
                "stream": True,
            }
            if tool_list is not None:
                skwargs["tools"] = tool_list
            stream = await client.chat.completions.create(**skwargs)
            acc_content = ""
            acc_tool_calls: dict[int, dict[str, str]] = {}
            finish_reason: str | None = None

            async for chunk in stream:
                if not chunk.choices:
                    continue
                ch = chunk.choices[0]
                if ch.finish_reason:
                    finish_reason = ch.finish_reason
                delta = ch.delta
                if delta.content:
                    acc_content += delta.content
                    yield {"type": "delta", "text": delta.content}
                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        i = tc.index
                        slot = acc_tool_calls.setdefault(i, {"id": "", "name": "", "arguments": ""})
                        if tc.id:
                            slot["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                slot["name"] += tc.function.name
                            if tc.function.arguments:
                                slot["arguments"] += tc.function.arguments

            if finish_reason == "tool_calls" and acc_tool_calls:
                tool_calls_list = []
                for idx in sorted(acc_tool_calls.keys()):
                    t = acc_tool_calls[idx]
                    tool_calls_list.append(
                        {
                            "id": t["id"],
                            "type": "function",
                            "function": {"name": t["name"], "arguments": t["arguments"]},
                        }
                    )
                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": acc_content or "",
                    "tool_calls": tool_calls_list,
                }
                api_messages.append(assistant_msg)
                for tc in tool_calls_list:
                    out = tools_mod.execute_tool(
                        tc["function"]["name"],
                        tc["function"]["arguments"] or "{}",
                    )
                    api_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": out,
                        }
                    )
                continue

            assistant_final = {"role": "assistant", "content": acc_content}
            api_messages.append(assistant_final)
            yield {"type": "done", "message": assistant_final, "api_messages": api_messages}
            return

        yield {"type": "error", "message": "Tool loop exceeded maximum iterations"}
    except Exception as e:  # noqa: BLE001
        yield {"type": "error", "message": str(e)}
