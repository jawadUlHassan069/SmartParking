/**
 * Assistant tab — a chat box for asking about car parks.
 *
 * - Signed out: a compact sign-in form appears here (the same wording as
 *   the Account page). Any question kept from another page is still waiting
 *   in the chat box after you sign in. Nothing is ever sent automatically.
 * - Signed in: every message carries your sign-in token. Friendly sentences
 *   are shown for busy/rate-limit and server problems; "Can't reach the
 *   server" appears only when the request truly cannot connect.
 */

import { useState, useRef, useEffect } from "react";
import { API_BASE } from "../api";
import { useAuth } from "../AuthContext";
import LoginForm from "../LoginForm";

// ── Chat UI (shown when signed in) ───────────────────────────────────────────

function ChatBox({ token, onSignedOut }) {
  const { chatDraft, setChatDraft } = useAuth();
  const [messages, setMessages] = useState([
    { role: "assistant",
      text: "Hi! Ask me about any car park — how busy it was, when it's busiest, or when it might fill up." },
  ]);
  const [input, setInput]     = useState(chatDraft);
  const [loading, setLoading] = useState(false);
  const bottomRef             = useRef(null);

  // If a question was kept for you (from another page or a session that
  // ended), load it into the box once. You still press Send yourself.
  useEffect(() => {
    if (chatDraft) {
      setInput(chatDraft);
      setChatDraft("");
    }
  }, [chatDraft, setChatDraft]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function send(e) {
    e.preventDefault();
    const text = input.trim();
    if (!text || loading) return;

    setMessages((prev) => [...prev, { role: "user", text }]);
    setInput("");
    setLoading(true);

    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message: text }),
      });

      // Sign-in expired -> back to the sign-in form, question kept.
      if (res.status === 401) {
        setChatDraft(text);
        onSignedOut("Your session ended. Please sign in again — your question is still waiting.");
        return;
      }

      // Friendly sentences for busy / server problems (already JSON from the API).
      let data = {};
      try {
        data = await res.json();
      } catch {
        data = {};
      }

      if (!res.ok) {
        let friendly;
        if (res.status === 429) {
          friendly = data.error || "The assistant is very busy right now. Please try again in a moment.";
        } else if (res.status === 502) {
          friendly = data.error || "The assistant service is having trouble. Please try again shortly.";
        } else if (res.status === 503) {
          friendly = data.error || "The assistant is not set up yet. Please try again later.";
        } else {
          friendly = data.error || data.detail || `The assistant could not answer (problem ${res.status}).`;
        }
        setMessages((prev) => [...prev, { role: "assistant", text: friendly }]);
        return;
      }

      setMessages((prev) => [...prev, { role: "assistant", text: data.reply }]);
    } catch {
      // Only a real connection failure lands here.
      setMessages((prev) => [...prev,
        { role: "assistant", text: "Can't reach the server. Please check that the backend is running and try again." }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card">
      <h2>Ask the assistant</h2>
      <p className="help">Chat about car parks — busy times, free spaces, or when a car park will fill.</p>
      <div className="chat-window">
        {messages.map((m, i) => (
          <div key={i} className={`chat-msg ${m.role}`}>{m.text}</div>
        ))}
        {loading && <div className="chat-msg assistant loading">Thinking…</div>}
        <div ref={bottomRef} />
      </div>
      <form onSubmit={send} className="chat-input-row">
        <input value={input} onChange={(e) => setInput(e.target.value)}
               placeholder="Ask about a car park…" disabled={loading} />
        <button className="btn" type="submit" disabled={loading || !input.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}

// ── Tab entry ────────────────────────────────────────────────────────────────

export default function Assistant() {
  const { token, logout } = useAuth();
  const [notice, setNotice] = useState(null);

  if (!token) {
    return (
      <LoginForm
        notice={notice ||
          "The assistant needs an account. Sign in or create one below — your question will be waiting in the chat box."}
      />
    );
  }

  return (
    <ChatBox
      token={token}
      onSignedOut={(msg) => { logout(); setNotice(msg); }}
    />
  );
}
