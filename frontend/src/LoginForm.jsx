/**
 * LoginForm.jsx — compact sign-in form used inside the Assistant tab
 * when the user is not logged in. The full Account page has its own,
 * richer layout; this component keeps the same plain-language wording
 * and friendly error mapping so behaviour stays consistent.
 */

import { useState } from "react";
import { API_BASE } from "./api";
import { useAuth } from "./AuthContext";
import { friendlyError } from "./errors";

export default function LoginForm({ notice }) {
  const { login } = useAuth();
  const [mode, setMode]         = useState("signin");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError]       = useState(null);
  const [loading, setLoading]  = useState(false);

  const isSignup = mode === "signup";

  async function post(path, body) {
    const res = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    return { ok: res.ok, status: res.status, data };
  }

  async function submit(e) {
    e.preventDefault();
    setError(null);
    if (username.trim() === "" || password === "") {
      setError("Please enter both a username and a password.");
      return;
    }
    if (isSignup && password.length < 6) {
      setError("Please use at least 6 characters for your password.");
      return;
    }

    setLoading(true);
    try {
      if (!isSignup) {
        const { ok, status, data } = await post("/auth/login", { username, password });
        if (ok) { login(data.access_token, username); return; }
        if (status === 429) {
          setError(`Too many attempts. Please wait ${data.retry_after_seconds} seconds and try again.`);
          return;
        }
        setError(friendlyError(data.error || data.detail) || "We could not sign you in with those details.");
        return;
      }
      const reg = await post("/auth/register", { username, password });
      if (!reg.ok) {
        setError(friendlyError(reg.data.error || reg.data.detail) || "We could not create that account.");
        return;
      }
      const res2 = await post("/auth/login", { username, password });
      if (res2.ok) login(res2.data.access_token, username);
      else setError("Account created — please sign in now.");
    } catch {
      setError("Can't reach the server. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card" style={{ maxWidth: "420px" }}>
      <h2>{isSignup ? "Create an account to chat" : "Sign in to use the assistant"}</h2>
      {notice && <div className="notice" style={{ marginBottom: "0.75rem" }}>{notice}</div>}

      <form onSubmit={submit}>
        <label style={{ display: "block", marginBottom: "0.6rem" }}>Username
          <input value={username} onChange={(e) => setUsername(e.target.value)}
                 autoComplete="username" required style={{ width: "100%" }} />
        </label>
        <label style={{ display: "block", marginBottom: "0.6rem" }}>Password
          <input type="password" value={password}
                 onChange={(e) => setPassword(e.target.value)}
                 autoComplete={isSignup ? "new-password" : "current-password"}
                 required style={{ width: "100%" }} />
        </label>

        {error && <div className="result error">{error}</div>}

        <button className="btn" type="submit" disabled={loading} style={{ width: "100%" }}>
          {loading ? "Please wait…" : (isSignup ? "Create account" : "Sign in")}
        </button>
      </form>

      <p className="hint" style={{ marginTop: "0.75rem", textAlign: "center" }}>
        {isSignup ? "Already have an account? " : "New here? "}
        <button type="button"
                onClick={() => { setMode(isSignup ? "signin" : "signup"); setError(null); }}
                style={{ background: "none", border: "none", color: "#0f3460",
                         textDecoration: "underline", cursor: "pointer", padding: 0 }}>
          {isSignup ? "Sign in instead" : "Create an account"}
        </button>
      </p>
    </div>
  );
}
