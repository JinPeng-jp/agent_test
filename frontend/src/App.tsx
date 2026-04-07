import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import {
  createSession,
  deleteSession,
  downloadExport,
  fetchMessages,
  fetchSessions,
  streamChat,
  type ChatMessage,
  type SessionRow,
} from "./api/client";

const SETTINGS_KEY = "agent_ui_settings_v1";

type Settings = {
  systemPrompt: string;
  model: string;
  temperature: number;
};

function loadSettings(): Settings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) {
      return { systemPrompt: "", model: "", temperature: 0.7 };
    }
    const p = JSON.parse(raw) as Partial<Settings>;
    return {
      systemPrompt: p.systemPrompt ?? "",
      model: p.model ?? "",
      temperature: typeof p.temperature === "number" ? p.temperature : 0.7,
    };
  } catch {
    return { systemPrompt: "", model: "", temperature: 0.7 };
  }
}

function saveSettings(s: Settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));
}

/** DashScope/OpenAI APIs expect names like qwen-plus, not console numeric IDs. */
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
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<Settings>(() => loadSettings());
  const streamingRef = useRef("");

  const refreshSessions = useCallback(async () => {
    try {
      const rows = await fetchSessions();
      setSessions(rows);
    } catch (e) {
      setError(String(e));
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
    if (activeId) void loadMessages(activeId);
    else setMessages([]);
  }, [activeId, loadMessages]);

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
      }
      await refreshSessions();
    } catch (e) {
      setError(String(e));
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
          if (sid) void loadMessages(sid);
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
    if (!activeId) return "新对话";
    return sessions.find((s) => s.id === activeId)?.title ?? activeId.slice(0, 8);
  }, [activeId, sessions]);

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="sidebar-header">
          <button type="button" onClick={() => void onNewChat()}>
            新对话
          </button>
          <button type="button" className="secondary" onClick={() => setSettingsOpen(true)}>
            设置
          </button>
        </div>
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
              <span className="session-title" title={s.title}>
                {s.title || s.id.slice(0, 8)}
              </span>
              <button
                type="button"
                className="secondary"
                onClick={(e) => {
                  e.stopPropagation();
                  void onDeleteSession(s.id);
                }}
              >
                删
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <main className="main">
        {error ? <div className="error-banner">{error}</div> : null}
        <div style={{ padding: "12px 20px", borderBottom: "1px solid var(--border)", color: "var(--muted)" }}>
          {title}
          {activeId ? (
            <span style={{ marginLeft: 12 }}>
              <button type="button" className="secondary" onClick={() => downloadExport(activeId, "md")}>
                导出 MD
              </button>{" "}
              <button type="button" className="secondary" onClick={() => downloadExport(activeId, "json")}>
                导出 JSON
              </button>
            </span>
          ) : null}
        </div>
        <div className="messages">
          {messages.map((m, i) => {
            const role = roleLabel(m);
            if (role === "tool") {
              return (
                <div key={i} className="msg assistant">
                  <div className="msg-meta">tool</div>
                  <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>{messageText(m)}</pre>
                </div>
              );
            }
            return (
              <div key={i} className={`msg ${role === "user" ? "user" : "assistant"}`}>
                <div className="msg-meta">{role}</div>
                {role === "assistant" ? (
                  <ReactMarkdown>{messageText(m)}</ReactMarkdown>
                ) : (
                  <div style={{ whiteSpace: "pre-wrap" }}>{messageText(m)}</div>
                )}
              </div>
            );
          })}
        </div>
        <div className="composer">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="输入消息…（Enter 发送，Shift+Enter 换行）"
            rows={2}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void onSend();
              }
            }}
            disabled={busy}
          />
          <button type="button" disabled={busy} onClick={() => void onSend()}>
            发送
          </button>
        </div>
      </main>

      {settingsOpen ? (
        <>
          <div className="drawer-backdrop" onClick={() => setSettingsOpen(false)} role="presentation" />
          <div className="drawer">
            <h3 style={{ margin: 0 }}>设置</h3>
            <label>
              系统提示词
              <textarea
                rows={5}
                value={settings.systemPrompt}
                onChange={(e) => applySettings({ ...settings, systemPrompt: e.target.value })}
              />
            </label>
            <label>
              模型名称（留空用后端 .env 的 DEFAULT_MODEL）
              <input
                value={settings.model}
                onChange={(e) => applySettings({ ...settings, model: e.target.value })}
                placeholder="例如 qwen-plus，不要填控制台纯数字 ID"
              />
            </label>
            {settings.model.trim() && /^\d+$/.test(settings.model.trim()) ? (
              <p style={{ margin: 0, fontSize: 13, color: "var(--muted)" }}>
                纯数字是控制台内部 ID，接口不识别。请改成 qwen-plus / qwen-turbo 等，或清空此项。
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
            <button type="button" onClick={() => setSettingsOpen(false)}>
              关闭
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}
