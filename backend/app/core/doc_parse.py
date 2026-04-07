"""Extract plain text from uploaded files (txt/md/pdf/docx)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path


MAX_EXTRACT_CHARS = 400_000

SUPPORTED_EXT = {".txt", ".md", ".markdown", ".csv", ".json", ".pdf", ".docx"}


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """Return (text, error_message). error_message empty on success."""
    name = filename or "file"
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED_EXT:
        return "", f"不支持的文件类型 {ext or '(无扩展名)'}，支持：{', '.join(sorted(SUPPORTED_EXT))}"

    try:
        if ext in (".txt", ".md", ".markdown", ".csv", ".json"):
            text = data.decode("utf-8", errors="replace")
        elif ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(data))
            parts: list[str] = []
            for page in reader.pages:
                parts.append(page.extract_text() or "")
            text = "\n".join(parts)
        elif ext == ".docx":
            from docx import Document

            doc = Document(BytesIO(data))
            text = "\n".join(p.text for p in doc.paragraphs)
        else:
            return "", "内部错误：未处理的扩展名"
    except Exception as e:  # noqa: BLE001
        return "", f"解析失败：{e}"

    text = text.strip()
    if not text:
        return "", "未能从文件中提取到文本（可能为扫描版 PDF 或空文件）"

    if len(text) > MAX_EXTRACT_CHARS:
        text = text[:MAX_EXTRACT_CHARS] + "\n\n[内容已截断至最大长度]"

    return text, ""
