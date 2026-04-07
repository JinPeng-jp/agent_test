import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import {
  createSession,
  deleteDocument,
  deleteSession,
  downloadExport,
  fetchDocumentFull,
  fetchDocuments,
  fetchMessages,
  fetchSessions,
  streamChat,
  uploadDocument,
  type ChatMessage,
  type SessionDocument,
  type SessionRow,
} from "./api/client";

const SETTINGS_KEY = "agent_ui_settings_v1";

type Settings = {
  systemPrompt: string;
  model: string;
  temperature: number;
  includeDocuments: boolean;
};

function loadSettings(): Settings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) {
      return { systemPrompt: "", model: "", temperature: 0.7, includeDocuments: true };
    }
    const p = JSON.parse(raw) as Partial<Settings>;
    return {
      systemPrompt: p.systemPrompt ?? "",
      model: p.model ?? "",
      temperature: typeof p.temperature === "number" ? p.temperature : 0.7,
      includeDocuments: p.includeDocuments !== false,
    };
  } catch {
    return { systemPrompt: "", model: "", temperature: 0.7, includeDocuments: true };
  }
}

function saveSettings(s: Settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));
}

function effectiveModelForApi(raw: string): string | null {
  const m = raw.trim();
  if (!m) return null;
  if (/^\d+$/.test(m)) return null;
  return m;
}

function messageText(m: ChatMessage): string {
  const c = m.content;
  if (typeof c === "string") return c;
  return "";
}

function roleLabel(m: ChatMessage): string {
  const r = m.role;
  return typeof r === "string" ? r : "unknown";
}

export default function App() {
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [documents, setDocuments] = useState<SessionDocument[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<Settings>(() => loadSettings());
  const [previewDoc, setPreviewDoc] = useState<{ filename: string; content: string } | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const streamingRef = useRef("");
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const refreshSessions = useCallback(async () => {
    try {
      const rows = await fetchSessions();
      setSessions(rows);
    } catch (e) {
      setError(String(e));
    }
  }, []);

  const loadDocuments = useCallback(async (id: string) => {
    try {
      const list = await fetchDocuments(id);
      setDocuments(list);
    } catch {
      setDocuments([]);
    }
  }, []);

  useEffect(() => {
    void refreshSessions();
  }, [refreshSessions]);

  const loadMessages = useCallback(async (id: string) => {
    try {
      const msgs = await fetchMessages(id);
      setMessages(msgs);
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    if (activeId) {
      void loadMessages(activeId);
      void loadDocuments(activeId);
    } else {
      setMessages([]);
      setDocuments([]);
    }
  }, [activeId, loadMessages, loadDocuments]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  const applySettings = (next: Settings) => {
    setSettings(next);
    saveSettings(next);
  };

  const onNewChat = async () => {
    setError(null);
    try {
      const { id } = await createSession();
      await refreshSessions();
      setActiveId(id);
      setMessages([]);
      setDocuments([]);
    } catch (e) {
      setError(String(e));
    }
  };

  const onSelectSession = (id: string) => {
    setActiveId(id);
    setError(null);
  };

  const onDeleteSession = async (id: string) => {
    setError(null);
    try {
      await deleteSession(id);
      if (activeId === id) {
        setActiveId(null);
        setMessages([]);
        setDocuments([]);
      }
      await refreshSessions();
    } catch (e) {
      setError(String(e));
    }
  };

  const onPickFile = () => fileInputRef.current?.click();

  const onFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    setUploadBusy(true);
    try {
      let sid = activeId;
      if (!sid) {
        const { id } = await createSession();
        sid = id;
        setActiveId(id);
        await refreshSessions();
      }
      await uploadDocument(sid, file);
      await loadDocuments(sid);
      await refreshSessions();
    } catch (err) {
      setError(String(err));
    } finally {
      setUploadBusy(false);
    }
  };

  const onRemoveDoc = async (docId: string) => {
    if (!activeId) return;
    try {
      await deleteDocument(activeId, docId);
      await loadDocuments(activeId);
    } catch (err) {
      setError(String(err));
    }
  };

  const onPreviewDoc = async (docId: string) => {
    if (!activeId) return;
    try {
      const row = await fetchDocumentFull(activeId, docId);
      setPreviewDoc({ filename: row.filename, content: row.content });
    } catch (err) {
      setError(String(err));
    }
  };

  const onSend = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setError(null);
    setBusy(true);

    const userMsg: ChatMessage = { role: "user", content: text };
    setMessages((m) => [...m, userMsg]);
    streamingRef.current = "";

    let sid = activeId;
    const assistantPlaceholder: ChatMessage = { role: "assistant", content: "" };
    setMessages((m) => [...m, assistantPlaceholder]);

    await streamChat(
      {
        session_id: sid,
        message: text,
        system_prompt: settings.systemPrompt || null,
        model: effectiveModelForApi(settings.model),
        temperature: settings.temperature,
        include_documents: settings.includeDocuments,
        document_context_max_chars: 24_000,
      },
      {
        onSession: (id) => {
          sid = id;
          setActiveId(id);
          void refreshSessions();
        },
        onDelta: (t) => {
          streamingRef.current += t;
          const acc = streamingRef.current;
          setMessages((prev) => {
            const copy = [...prev];
            const last = copy[copy.length - 1];
            if (last && roleLabel(last) === "assistant") {
              copy[copy.length - 1] = { ...last, content: acc };
            }
            return copy;
          });
        },
        onDone: () => {
          streamingRef.current = "";
          if (sid) {
            void loadMessages(sid);
            void loadDocuments(sid);
          }
          void refreshSessions();
        },
        onError: (msg) => {
          setError(msg);
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && roleLabel(last) === "assistant") {
              return prev.slice(0, -1);
            }
            return prev;
          });
        },
      },
    );

    setBusy(false);
  };

  const title = useMemo(() => {
    if (!activeId) return "开始对话";
    return sessions.find((s) => s.id === activeId)?.title ?? "对话";
  }, [activeId, sessions]);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <h1>Agent Studio</h1>
          <p>对话 · 文档 · OpenAI 兼容接口</p>
        </div>
        <div className="sidebar-actions">
          <button type="button" className="btn btn-primary btn-block" onClick={() => void onNewChat()}>
            新对话
          </button>
          <button type="button" className="btn btn-secondary btn-block" onClick={() => setSettingsOpen(true)}>
            偏好设置
          </button>
        </div>
        <div className="session-list-wrap">
          <div className="label">历史会话</div>
          <ul className="session-list">
            {sessions.map((s) => (
              <li
                key={s.id}
                className={`session-item ${s.id === activeId ? "active" : ""}`}
                onClick={() => onSelectSession(s.id)}
                onKeyDown={(e) => e.key === "Enter" && onSelectSession(s.id)}
                role="button"
                tabIndex={0}
              >
                <span className="session-dot" aria-hidden />
                <span className="session-title" title={s.title}>
                  {s.title || s.id.slice(0, 8)}
                </span>
                <button
                  type="button"
                  className="btn btn-ghost"
                  title="删除"
                  onClick={(ev) => {
                    ev.stopPropagation();
                    void onDeleteSession(s.id);
                  }}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        </div>
      </aside>

      <main className="main">
        <input
          ref={fileInputRef}
          type="file"
          accept=".txt,.md,.markdown,.pdf,.docx,.csv,.json"
          onChange={(e) => void onFileChange(e)}
          aria-hidden
        />
        {error ? <div className="error-toast">{error}</div> : null}
        <header className="topbar">
          <span className="topbar-title">{title}</span>
          <div className="topbar-actions">
            {activeId ? (
              <>
                <button type="button" className="btn btn-secondary" onClick={() => downloadExport(activeId, "md")}>
                  导出 MD
                </button>
                <button type="button" className="btn btn-secondary" onClick={() => downloadExport(activeId, "json")}>
                  导出 JSON
                </button>
              </>
            ) : null}
          </div>
        </header>

        {activeId ? (
          <div className="doc-strip">
            <div className="doc-strip-head">
              <span>会话文档</span>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={uploadBusy}
                onClick={() => void onPickFile()}
              >
                {uploadBusy ? "上传中…" : "上传文件"}
              </button>
            </div>
            {documents.length === 0 ? (
              <p style={{ margin: 0, fontSize: 13, color: "var(--muted)" }}>
                支持 TXT、Markdown、PDF、Word（.docx）、CSV、JSON。上传后模型可在回复中参考文档内容。
              </p>
            ) : (
              <div className="doc-chips">
                {documents.map((d) => (
                  <span key={d.id} className="doc-chip" title={d.preview}>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      style={{ padding: "0 6px 0 0", maxWidth: 180, overflow: "hidden", textOverflow: "ellipsis" }}
                      onClick={() => void onPreviewDoc(d.id)}
                    >
                      {d.filename}
                    </button>
                    <span style={{ color: "var(--muted)", flexShrink: 0 }}>{d.char_count} 字</span>
                    <button type="button" title="移除" onClick={() => void onRemoveDoc(d.id)}>
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        ) : null}

        <div className="messages">
          {!activeId && messages.length === 0 ? (
            <div className="empty-chat">
              <h2>欢迎使用</h2>
              <p>点击「新对话」或先上传文档开始。左侧可切换历史会话。</p>
            </div>
          ) : (
            <div className="messages-inner">
              {messages.map((m, i) => {
                const role = roleLabel(m);
                if (role === "tool") {
                  return (
                    <div key={i} className="msg-row assistant">
                      <div className="msg-avatar" aria-hidden>
                        T
                      </div>
                      <div className="msg-bubble">
                        <div className="msg-meta">工具输出</div>
                        <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>{messageText(m)}</pre>
                      </div>
                    </div>
                  );
                }
                const isUser = role === "user";
                return (
                  <div key={i} className={`msg-row ${isUser ? "user" : "assistant"}`}>
                    <div className="msg-avatar" aria-hidden>
                      {isUser ? "我" : "AI"}
                    </div>
                    <div className="msg-bubble">
                      <div className="msg-meta">{isUser ? "你" : "助手"}</div>
                      {role === "assistant" ? (
                        <div className="markdown-body">
                          <ReactMarkdown>{messageText(m)}</ReactMarkdown>
                        </div>
                      ) : (
                        <div style={{ whiteSpace: "pre-wrap" }}>{messageText(m)}</div>
                      )}
                    </div>
                  </div>
                );
              })}
              <div ref={messagesEndRef} />
            </div>
          )}
        </div>

        <div className="composer-wrap">
          <div className="composer">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                activeId
                  ? "输入消息，Enter 发送 · Shift+Enter 换行"
                  : "可选：先上传文档，或直接输入开场白（将自动创建会话）"
              }
              rows={2}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void onSend();
                }
              }}
              disabled={busy}
            />
            <div className="composer-side">
              {!activeId ? (
                <button type="button" className="btn btn-secondary" disabled={uploadBusy} onClick={() => void onPickFile()}>
                  上传
                </button>
              ) : null}
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void onSend()}>
                发送
              </button>
            </div>
          </div>
        </div>
      </main>

      {settingsOpen ? (
        <>
          <div className="drawer-backdrop" onClick={() => setSettingsOpen(false)} role="presentation" />
          <div className="drawer">
            <h3>偏好设置</h3>
            <label>
              系统提示词
              <textarea
                rows={5}
                value={settings.systemPrompt}
                onChange={(e) => applySettings({ ...settings, systemPrompt: e.target.value })}
              />
            </label>
            <label>
              模型名称（留空用后端 DEFAULT_MODEL）
              <input
                value={settings.model}
                onChange={(e) => applySettings({ ...settings, model: e.target.value })}
                placeholder="例如 qwen-plus"
              />
            </label>
            {settings.model.trim() && /^\d+$/.test(settings.model.trim()) ? (
              <p style={{ margin: 0, fontSize: 13, color: "var(--muted)" }}>
                纯数字为控制台 ID，请改为模型名或留空。
              </p>
            ) : null}
            <label>
              Temperature（0–2）
              <input
                type="number"
                min={0}
                max={2}
                step={0.1}
                value={settings.temperature}
                onChange={(e) =>
                  applySettings({ ...settings, temperature: Number.parseFloat(e.target.value) || 0 })
                }
              />
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={settings.includeDocuments}
                onChange={(e) => applySettings({ ...settings, includeDocuments: e.target.checked })}
              />
              <span>回复时附带本会话已上传的文档（作为上下文）</span>
            </label>
            <button type="button" className="btn btn-primary" onClick={() => setSettingsOpen(false)}>
              完成
            </button>
          </div>
        </>
      ) : null}

      {previewDoc ? (
        <div className="modal-backdrop" role="presentation" onClick={() => setPreviewDoc(null)}>
          <div className="modal" role="dialog" onClick={(e) => e.stopPropagation()}>
            <header>
              <span>{previewDoc.filename}</span>
              <button type="button" className="btn btn-secondary" onClick={() => setPreviewDoc(null)}>
                关闭
              </button>
            </header>
            <div className="body">{previewDoc.content}</div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
