import uuid
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.core import store
from app.core.doc_parse import extract_text

router = APIRouter()

MAX_UPLOAD_BYTES = 15 * 1024 * 1024


@router.post("/{session_id}/documents")
async def upload_document(
    session_id: str,
    file: Annotated[UploadFile, File(description="txt / md / pdf / docx / csv / json")],
) -> dict:
    if not await store.get_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大（上限 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB）",
        )

    name = file.filename or "upload"
    text, err = extract_text(name, raw)
    if err:
        raise HTTPException(status_code=400, detail=err)

    doc_id = str(uuid.uuid4())
    await store.add_document(session_id, doc_id, name, file.content_type, text)
    preview = text[:600] + ("…" if len(text) > 600 else "")
    return {
        "id": doc_id,
        "filename": name,
        "char_count": len(text),
        "preview": preview,
    }


@router.get("/{session_id}/documents")
async def list_documents(session_id: str) -> list[dict]:
    if not await store.get_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    return await store.list_documents(session_id)


@router.get("/{session_id}/documents/{doc_id}")
async def get_document(session_id: str, doc_id: str) -> dict:
    row = await store.get_document(session_id, doc_id)
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    return row


@router.delete("/{session_id}/documents/{doc_id}")
async def remove_document(session_id: str, doc_id: str) -> dict[str, bool]:
    ok = await store.delete_document(session_id, doc_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"deleted": True}
