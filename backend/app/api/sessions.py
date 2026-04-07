import json
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.core import store

router = APIRouter()


class CreateSessionBody(BaseModel):
    title: str = ""


class PatchSessionBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


@router.get("")
async def list_sessions() -> list[dict[str, Any]]:
    return await store.list_sessions()


@router.post("")
async def create_session(body: CreateSessionBody) -> dict[str, str]:
    sid = await store.create_session(body.title)
    return {"id": sid}


@router.get("/{session_id}")
async def get_session(session_id: str) -> dict[str, Any]:
    row = await store.get_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    return row


@router.patch("/{session_id}")
async def patch_session(session_id: str, body: PatchSessionBody) -> dict[str, str]:
    if not await store.get_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    await store.update_session_title(session_id, body.title)
    return {"id": session_id, "title": body.title}


@router.delete("/{session_id}")
async def delete_session(session_id: str) -> dict[str, bool]:
    ok = await store.delete_session(session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": True}


@router.get("/{session_id}/messages")
async def get_messages(session_id: str) -> list[dict[str, Any]]:
    if not await store.get_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    return await store.load_messages(session_id)


@router.get("/{session_id}/export.md")
async def export_md(session_id: str) -> Response:
    text = await store.export_session_markdown(session_id)
    if text is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return Response(
        content=text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{session_id}.md"'},
    )


@router.get("/{session_id}/export.json")
async def export_json(session_id: str) -> Response:
    data = await store.export_session_json(session_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Session not found")
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    return Response(
        content=raw,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{session_id}.json"'},
    )
