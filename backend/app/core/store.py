import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite

from app.core.config import get_settings


def _db_path() -> Path:
    return get_settings().data_dir / "agent.db"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


async def init_db() -> None:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                body TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
                UNIQUE(session_id, seq)
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                mime TEXT,
                char_count INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )
            """
        )
        await db.commit()


async def create_session(title: str = "") -> str:
    sid = str(uuid.uuid4())
    now = _now_iso()
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (sid, title or "新对话", now, now),
        )
        await db.commit()
    return sid


async def list_sessions() -> list[dict]:
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC"
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def get_session(session_id: str) -> dict | None:
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, title, created_at, updated_at FROM sessions WHERE id = ?",
            (session_id,),
        )
        row = await cur.fetchone()
    return dict(row) if row else None


async def delete_session(session_id: str) -> bool:
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("DELETE FROM documents WHERE session_id = ?", (session_id,))
        await db.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        cur = await db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await db.commit()
        return cur.rowcount > 0


async def touch_session(session_id: str) -> None:
    now = _now_iso()
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        await db.commit()


async def update_session_title(session_id: str, title: str) -> None:
    now = _now_iso()
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            (title, now, session_id),
        )
        await db.commit()


async def next_seq(session_id: str) -> int:
    async with aiosqlite.connect(_db_path()) as db:
        cur = await db.execute(
            "SELECT COALESCE(MAX(seq), -1) + 1 FROM messages WHERE session_id = ?",
            (session_id,),
        )
        row = await cur.fetchone()
    return int(row[0])


async def append_message(session_id: str, body: dict) -> int:
    seq = await next_seq(session_id)
    payload = json.dumps(body, ensure_ascii=False)
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            "INSERT INTO messages (session_id, seq, body) VALUES (?, ?, ?)",
            (session_id, seq, payload),
        )
        await db.commit()
    await touch_session(session_id)
    return seq


async def load_messages(session_id: str) -> list[dict]:
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT body FROM messages WHERE session_id = ? ORDER BY seq ASC",
            (session_id,),
        )
        rows = await cur.fetchall()
    return [json.loads(r["body"]) for r in rows]


async def export_session_markdown(session_id: str) -> str | None:
    session = await get_session(session_id)
    if not session:
        return None
    msgs = await load_messages(session_id)
    lines = [f"# {session['title']}", ""]
    for m in msgs:
        role = m.get("role", "")
        content = m.get("content")
        if role == "tool":
            lines.append(f"## tool ({m.get('name', '')})")
            lines.append(f"```\n{content}\n```")
            lines.append("")
            continue
        if role == "assistant" and m.get("tool_calls"):
            lines.append("## assistant (tool_calls)")
            lines.append(f"```json\n{json.dumps(m['tool_calls'], ensure_ascii=False, indent=2)}\n```")
            lines.append("")
        if content:
            lines.append(f"## {role}")
            lines.append(str(content))
            lines.append("")
    return "\n".join(lines).strip() + "\n"


async def export_session_json(session_id: str) -> dict | None:
    session = await get_session(session_id)
    if not session:
        return None
    msgs = await load_messages(session_id)
    return {"session": session, "messages": msgs}


async def add_document(
    session_id: str,
    doc_id: str,
    filename: str,
    mime: str | None,
    content: str,
) -> None:
    now = _now_iso()
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            """
            INSERT INTO documents (id, session_id, filename, mime, char_count, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (doc_id, session_id, filename, mime, len(content), content, now),
        )
        await db.commit()
    await touch_session(session_id)


async def list_documents(session_id: str) -> list[dict]:
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, filename, mime, char_count, created_at,
                   SUBSTR(content, 1, 240) AS preview
            FROM documents WHERE session_id = ? ORDER BY created_at ASC
            """,
            (session_id,),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def get_document(session_id: str, doc_id: str) -> dict | None:
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, session_id, filename, mime, char_count, content, created_at
            FROM documents WHERE session_id = ? AND id = ?
            """,
            (session_id, doc_id),
        )
        row = await cur.fetchone()
    return dict(row) if row else None


async def delete_document(session_id: str, doc_id: str) -> bool:
    async with aiosqlite.connect(_db_path()) as db:
        cur = await db.execute(
            "DELETE FROM documents WHERE session_id = ? AND id = ?",
            (session_id, doc_id),
        )
        await db.commit()
        ok = cur.rowcount > 0
    if ok:
        await touch_session(session_id)
    return ok


async def documents_context_text(session_id: str, max_total_chars: int) -> str:
    """Concatenate document bodies for LLM context, newest last, hard-truncated."""
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT filename, content FROM documents WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        )
        rows = await cur.fetchall()
    if not rows:
        return ""
    parts: list[str] = []
    used = 0
    for r in rows:
        header = f"### 文件：{r['filename']}\n\n"
        body = str(r["content"])
        chunk = header + body + "\n\n"
        if used + len(chunk) > max_total_chars:
            remain = max_total_chars - used - len(header) - 20
            if remain < 200:
                break
            chunk = header + body[:remain] + "\n\n[此文件在上下文中已截断]\n\n"
        parts.append(chunk)
        used += len(chunk)
        if used >= max_total_chars:
            break
    return "".join(parts).strip()
