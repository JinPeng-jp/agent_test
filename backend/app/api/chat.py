import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core import store
from app.core.config import get_settings
from app.core.document_context import merge_system_with_documents
from app.core.llm import chat_completion, chat_completion_stream, with_system_prompt

router = APIRouter()


class ChatBody(BaseModel):
    session_id: str | None = None
    message: str = Field(..., min_length=1)
    system_prompt: str | None = None
    model: str | None = None
    temperature: float = Field(default=0.7, ge=0, le=2)
    include_documents: bool = True
    document_context_max_chars: int = Field(default=24_000, ge=0, le=200_000)


def _sse(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _persist_from_completion(
    session_id: str, api_messages: list[dict[str, Any]], start_len: int
) -> None:
    for m in api_messages[start_len:]:
        await store.append_message(session_id, m)


@router.post("")
async def chat(body: ChatBody) -> dict[str, Any]:
    s = get_settings()
    if not s.openai_api_key or s.openai_api_key == "missing-key":
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured")

    model = body.model or s.default_model
    use_tools = s.enable_tools

    session_id = body.session_id
    if not session_id:
        session_id = await store.create_session()
    elif not await store.get_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")

    history = await store.load_messages(session_id)
    user_msg: dict[str, Any] = {"role": "user", "content": body.message}
    await store.append_message(session_id, user_msg)

    base = history + [user_msg]
    doc_text = ""
    if body.include_documents and body.document_context_max_chars > 0:
        doc_text = await store.documents_context_text(
            session_id, body.document_context_max_chars
        )
    merged_sys = merge_system_with_documents(body.system_prompt, doc_text)
    messages = with_system_prompt(base, merged_sys)
    start_len = len(messages)

    assistant, api_messages = await chat_completion(
        messages,
        model=model,
        temperature=body.temperature,
        use_tools=use_tools,
    )

    await _persist_from_completion(session_id, api_messages, start_len)

    title = await store.get_session(session_id)
    if title and title.get("title") in ("", "新对话") and len(history) == 0:
        snippet = body.message.strip().replace("\n", " ")[:40]
        if snippet:
            await store.update_session_title(session_id, snippet)

    return {
        "session_id": session_id,
        "message": assistant,
    }


async def _stream_events(body: ChatBody) -> AsyncIterator[str]:
    s = get_settings()
    if not s.openai_api_key or s.openai_api_key == "missing-key":
        yield _sse({"type": "error", "message": "OPENAI_API_KEY is not configured"})
        return

    model = body.model or s.default_model
    use_tools = s.enable_tools

    session_id = body.session_id
    if not session_id:
        session_id = await store.create_session()
    elif not await store.get_session(session_id):
        yield _sse({"type": "error", "message": "Session not found"})
        return

    history = await store.load_messages(session_id)
    user_msg = {"role": "user", "content": body.message}
    await store.append_message(session_id, user_msg)

    base = history + [user_msg]
    doc_text = ""
    if body.include_documents and body.document_context_max_chars > 0:
        doc_text = await store.documents_context_text(
            session_id, body.document_context_max_chars
        )
    merged_sys = merge_system_with_documents(body.system_prompt, doc_text)
    messages = with_system_prompt(base, merged_sys)
    start_len = len(messages)

    yield _sse({"type": "session", "session_id": session_id})

    try:
        async for ev in chat_completion_stream(
            messages,
            model=model,
            temperature=body.temperature,
            use_tools=use_tools,
        ):
            if ev["type"] == "delta":
                yield _sse({"type": "delta", "text": ev["text"]})
            elif ev["type"] == "done":
                api_messages = ev["api_messages"]
                await _persist_from_completion(session_id, api_messages, start_len)
                title_row = await store.get_session(session_id)
                if title_row and title_row.get("title") in ("", "新对话") and len(history) == 0:
                    snippet = body.message.strip().replace("\n", " ")[:40]
                    if snippet:
                        await store.update_session_title(session_id, snippet)
                yield _sse({"type": "done", "message": ev["message"]})
            elif ev["type"] == "error":
                yield _sse({"type": "error", "message": ev["message"]})
    except Exception as e:  # noqa: BLE001
        yield _sse({"type": "error", "message": str(e)})


@router.post("/stream")
async def chat_stream(body: ChatBody) -> StreamingResponse:
    return StreamingResponse(
        _stream_events(body),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
