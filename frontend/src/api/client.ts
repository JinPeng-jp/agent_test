const API_PREFIX = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

function url(path: string): string {
  if (API_PREFIX) {
    return `${API_PREFIX}${path}`;
  }
  return path;
}

export type SessionRow = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type ChatMessage = Record<string, unknown>;

export async function fetchSessions(): Promise<SessionRow[]> {
  const r = await fetch(url("/api/sessions"));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function createSession(title?: string): Promise<{ id: string }> {
  const r = await fetch(url("/api/sessions"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title ?? "" }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function deleteSession(id: string): Promise<void> {
  const r = await fetch(url(`/api/sessions/${id}`), { method: "DELETE" });
  if (!r.ok) throw new Error(await r.text());
}

export async function fetchMessages(sessionId: string): Promise<ChatMessage[]> {
  const r = await fetch(url(`/api/sessions/${sessionId}/messages`));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export type StreamHandlers = {
  onSession?: (sessionId: string) => void;
  onDelta?: (text: string) => void;
  onDone?: () => void;
  onError?: (message: string) => void;
};

export type SessionDocument = {
  id: string;
  filename: string;
  mime: string | null;
  char_count: number;
  created_at: string;
  preview: string;
};

export async function fetchDocuments(sessionId: string): Promise<SessionDocument[]> {
  const r = await fetch(url(`/api/sessions/${sessionId}/documents`));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function uploadDocument(
  sessionId: string,
  file: File,
): Promise<{ id: string; filename: string; char_count: number; preview: string }> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(url(`/api/sessions/${sessionId}/documents`), {
    method: "POST",
    body: fd,
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function deleteDocument(sessionId: string, docId: string): Promise<void> {
  const r = await fetch(url(`/api/sessions/${sessionId}/documents/${docId}`), { method: "DELETE" });
  if (!r.ok) throw new Error(await r.text());
}

export async function fetchDocumentFull(sessionId: string, docId: string): Promise<{
  id: string;
  content: string;
  filename: string;
  char_count: number;
}> {
  const r = await fetch(url(`/api/sessions/${sessionId}/documents/${docId}`));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function streamChat(
  body: {
    session_id?: string | null;
    message: string;
    system_prompt?: string | null;
    model?: string | null;
    temperature: number;
    include_documents?: boolean;
    document_context_max_chars?: number;
  },
  handlers: StreamHandlers,
): Promise<void> {
  const r = await fetch(url("/api/chat/stream"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      include_documents: true,
      document_context_max_chars: 24_000,
      ...body,
    }),
  });
  if (!r.ok || !r.body) {
    handlers.onError?.(await r.text());
    return;
  }

  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const flushLine = (line: string) => {
    if (!line.startsWith("data:")) return;
    const payload = line.slice(5).trim();
    if (!payload) return;
    let data: Record<string, unknown>;
    try {
      data = JSON.parse(payload) as Record<string, unknown>;
    } catch {
      return;
    }
    const typ = data.type;
    if (typ === "session" && typeof data.session_id === "string") {
      handlers.onSession?.(data.session_id);
    } else if (typ === "delta" && typeof data.text === "string") {
      handlers.onDelta?.(data.text);
    } else if (typ === "done") {
      handlers.onDone?.();
    } else if (typ === "error") {
      handlers.onError?.(typeof data.message === "string" ? data.message : "Unknown error");
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const block of parts) {
      for (const line of block.split("\n")) {
        flushLine(line.trim());
      }
    }
  }
  if (buffer.trim()) {
    for (const line of buffer.split("\n")) {
      flushLine(line.trim());
    }
  }
}

export function downloadExport(sessionId: string, ext: "md" | "json"): void {
  const path =
    ext === "md"
      ? `/api/sessions/${sessionId}/export.md`
      : `/api/sessions/${sessionId}/export.json`;
  window.open(url(path), "_blank");
}
