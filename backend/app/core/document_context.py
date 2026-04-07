"""Merge user system prompt with extracted document text for the LLM."""


def merge_system_with_documents(system_prompt: str | None, doc_block: str) -> str | None:
    chunks: list[str] = []
    if system_prompt and system_prompt.strip():
        chunks.append(system_prompt.strip())
    if doc_block.strip():
        chunks.append(
            "---\n以下为本会话已上传文档的合并摘录（供参考；若与用户最新指令冲突，以用户消息为准）：\n"
            + doc_block.strip()
        )
    if not chunks:
        return None
    return "\n\n".join(chunks)
