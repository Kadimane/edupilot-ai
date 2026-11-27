import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api";
import type { AIChatMessage } from "../types";
import { Icon } from "./Icon";

interface AssistantProps {
  token: string;
  schoolId: string;
}

interface ChatEntry extends AIChatMessage {
  id: number;
  failed?: boolean;
}

const suggestions = [
  "How many active classes do we have?",
  "Summarize attendance for this school",
  "Find a student by name",
];

function toHistory(entries: ChatEntry[]): AIChatMessage[] {
  return entries
    .filter((entry) => !entry.failed)
    .slice(-6)
    .map(({ role, content }) => ({ role, content: content.slice(-1000) }));
}

export function Assistant({ token, schoolId }: AssistantProps) {
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const messageEnd = useRef<HTMLDivElement>(null);
  const nextId = useRef(0);

  useEffect(() => {
    messageEnd.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [messages, loading]);

  async function sendMessage(value: string) {
    const question = value.trim();
    if (!question || loading) return;
    const previousMessages = messages;
    const userEntry: ChatEntry = { id: nextId.current++, role: "user", content: question };
    setMessages((current) => [...current, userEntry]);
    setDraft("");
    setError(null);
    setLoading(true);
    try {
      const response = await api.chat(token, schoolId, question, toHistory(previousMessages));
      setMessages((current) => [
        ...current,
        { id: nextId.current++, role: "assistant", content: response.message },
      ]);
    } catch (reason) {
      setMessages((current) =>
        current.map((entry) => (entry.id === userEntry.id ? { ...entry, failed: true } : entry)),
      );
      setError(reason instanceof Error ? reason.message : "The assistant could not answer right now.");
    } finally {
      setLoading(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendMessage(draft);
  }

  return (
    <div className="assistant-layout">
      <section className="assistant-main surface-card">
        <header className="assistant-header">
          <span className="assistant-avatar"><Icon name="spark" /></span>
          <div>
            <h1>EduPilot Assistant</h1>
            <p>Ask questions about your school’s operations</p>
          </div>
          <span className="online-indicator">School data only</span>
        </header>

        <div aria-live="polite" className="chat-messages" role="log">
          {messages.length === 0 ? (
            <div className="chat-welcome">
              <span className="welcome-spark"><Icon name="spark" /></span>
              <h2>How can I help today?</h2>
              <p>Get answers about classes, students, enrollments, attendance, and grades.</p>
              <div className="suggestion-list">
                {suggestions.map((suggestion) => (
                  <button
                    className="suggestion-chip"
                    key={suggestion}
                    onClick={() => void sendMessage(suggestion)}
                    type="button"
                  >
                    {suggestion}<Icon name="arrow" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((message) => (
              <article
                className={`chat-message ${message.role === "user" ? "from-user" : "from-assistant"}${message.failed ? " message-failed" : ""}`}
                key={message.id}
              >
                {message.role === "assistant" && <span className="message-avatar"><Icon name="spark" /></span>}
                <div className="message-content">
                  <span className="message-author">{message.role === "user" ? "You" : "EduPilot"}</span>
                  <p>{message.content}</p>
                  {message.failed && <small>Message was not sent.</small>}
                </div>
              </article>
            ))
          )}
          {loading && (
            <div className="chat-message from-assistant" role="status">
              <span className="message-avatar"><Icon name="spark" /></span>
              <div className="message-content"><span className="message-author">EduPilot</span><p className="typing-indicator"><i /><i /><i /> Looking across your school data…</p></div>
            </div>
          )}
          <div ref={messageEnd} />
        </div>
        {error && <div className="chat-error" role="alert">{error}</div>}
        <form className="chat-composer" onSubmit={submit}>
          <label className="sr-only" htmlFor="assistant-question">Ask EduPilot a question</label>
          <textarea
            id="assistant-question"
            maxLength={2000}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void sendMessage(draft);
              }
            }}
            placeholder="Ask a question about your school…"
            rows={1}
            value={draft}
          />
          <button
            aria-label="Send message"
            className="send-button"
            disabled={!draft.trim() || loading}
            type="submit"
          >
            <Icon name="send" />
          </button>
          <small>Answers use authorized school data. Avoid sharing sensitive personal information.</small>
        </form>
      </section>
      <aside className="assistant-aside">
        <section className="surface-card assistant-help-card">
          <div className="assistant-help-icon"><Icon name="shield" /></div>
          <h2>Grounded in your data</h2>
          <p>EduPilot uses read-only school tools to answer questions. It won’t invent records or take sensitive actions.</p>
        </section>
        <section className="surface-card assistant-topics">
          <span className="eyebrow">YOU CAN ASK ABOUT</span>
          {["Classes and teachers", "Students and enrollment", "Attendance summaries", "Assessment grades"].map((topic) => (
            <div className="topic-row" key={topic}><span className="topic-check"><Icon name="check" /></span>{topic}</div>
          ))}
          <p>Some information may require an administrator or teacher role.</p>
        </section>
      </aside>
    </div>
  );
}
