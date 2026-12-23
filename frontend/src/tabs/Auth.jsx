/**
 * Account page ("Account" tab)
 *
 * Logged out: centred two-column card — left a short honest pitch,
 * right a Sign in / Create account form (show-hide password, confirm
 * password and a strength hint on sign-up, inline friendly errors,
 * loading state on the button). Only username + password are sent.
 *
 * Logged in: shows the sign-in guard summary with plain rows and a
 * live countdown when locked, plus Log out and Refresh buttons.
 */

import { useState, useEffect, useRef } from "react";
import { useAuth } from "../AuthContext";
import { API_BASE } from "../api";
import { friendlyError } from "../errors";

// ── Password strength hint (sign-up only) ────────────────────────────────────

function strengthOf(pw) {
  let score = 0;
  if (pw.length >= 6) score++;
  if (pw.length >= 10) score++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score++;
  if (/\d/.test(pw)) score++;
  if (score <= 1) return { label: "Weak", color: "#c0392b" };
  if (score <= 2) return { label: "Fair", color: "#e67e22" };
  if (score <= 3) return { label: "Good", color: "#856404" };
  return { label: "Strong", color: "#155724" };
}

// ── Sign-in / sign-up form (right column) ────────────────────────────────────

function SignInForm() {
  const { login } = useAuth();
  const [mode, setMode]             = useState("signin");   // "signin" | "signup"
  const [username, setUsername]     = useState("");
  const [password, setPassword]     = useState("");
  const [confirm, setConfirm]      = useState("");
  const [showPw, setShowPw]         = useState(false);
  const [error, setError]           = useState(null);
  const [loading, setLoading]       = useState(false);

  const isSignup = mode === "signup";
  const strength = strengthOf(password);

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
    if (isSignup) {
      if (password !== confirm) {
        setError("The two passwords do not match.");
        return;
      }
      if (password.length < 6) {
        setError("Please use at least 6 characters for your password.");
        return;
      }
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

      // Sign-up: create the account, then sign straight in.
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
    <form onSubmit={submit}>
      <h2>{isSignup ? "Create account" : "Sign in"}</h2>
      <p className="help">
        {isSignup ? "Choose a username and password." : "Use your username and password."}
      </p>

      <label style={{ display: "block", marginBottom: "0.6rem" }}>Username
        <input value={username} onChange={(e) => setUsername(e.target.value)}
               autoComplete="username" required style={{ width: "100%" }} />
      </label>

      <label style={{ display: "block", marginBottom: "0.6rem" }}>Password
        <span style={{ float: "right", fontSize: "0.8rem" }}>
          <button type="button" onClick={() => setShowPw(!showPw)}
                  style={{ background: "none", border: "none", color: "#0f3460",
                           textDecoration: "underline", cursor: "pointer", padding: 0 }}>
            {showPw ? "Hide" : "Show"}
          </button>
        </span>
        <input type={showPw ? "text" : "password"} value={password}
               onChange={(e) => setPassword(e.target.value)}
               autoComplete={isSignup ? "new-password" : "current-password"}
               required style={{ width: "100%" }} />
      </label>

      {isSignup && (
        <>
          <label style={{ display: "block", marginBottom: "0.4rem" }}>Confirm password
            <input type={showPw ? "text" : "password"} value={confirm}
                   onChange={(e) => setConfirm(e.target.value)}
                   autoComplete="new-password" required style={{ width: "100%" }} />
          </label>
          {password && (
            <div className="hint" style={{ marginBottom: "0.6rem", color: strength.color }}>
              Password strength: {strength.label}
            </div>
          )}
        </>
      )}

      {error && <div className="result error">{error}</div>}

      <button className="btn" type="submit" disabled={loading}
              style={{ width: "100%", marginTop: "0.5rem" }}>
        {loading ? "Please wait…" : (isSignup ? "Create account" : "Sign in")}
      </button>

      <p className="hint" style={{ marginTop: "0.75rem", textAlign: "center" }}>
        {isSignup ? "Already have an account? " : "New here? "}
        <button type="button"
                onClick={() => { setMode(isSignup ? "signin" : "signup"); setError(null); setConfirm(""); }}
                style={{ background: "none", border: "none", color: "#0f3460",
                         textDecoration: "underline", cursor: "pointer", padding: 0 }}>
          {isSignup ? "Sign in instead" : "Create an account"}
        </button>
      </p>
    </form>
  );
}

// ── Guard summary (logged in) ────────────────────────────────────────────────

function GuardSummary({ token }) {
  const [guard, setGuard]     = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError]     = useState(null);
  const [nowTs, setNowTs]     = useState(Date.now());

  async function refresh() {
    setLoading(true); setError(null);
    try {
      const res = await fetch(`${API_BASE}/auth/guard-status`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) setGuard(data);
      else setError(friendlyError(data.detail || data.error));
    } catch {
      setError("Can't reach the server.");
    } finally {
      setLoading(false);
    }
  }

  // Load automatically when the page opens while signed in.
  useEffect(() => { refresh(); }, []);

  // Live countdown while locked: tick once a second.
  const timerRef = useRef(null);
  useEffect(() => {
    if (guard?.locked) {
      timerRef.current = setInterval(() => setNowTs(Date.now()), 1000);
    }
    return () => clearInterval(timerRef.current);
  }, [guard?.locked]);

  if (loading) return <p className="loading">Checking your sign-in activity…</p>;
  if (error)   return <div className="result error">{error}</div>;

  const locked   = guard.locked;
  const summary  = locked
    ? { text: "Locked — too many failed sign-ins", cls: "full" }
    : guard.score >= 1.5 || guard.rapid_attempts
      ? { text: "Be careful — unusual sign-in attempts", cls: "limited" }
      : { text: "All good", cls: "available" };

  // Live countdown text from retry_after_seconds.
  let retryText = "No wait";
  if (locked && guard.retry_after_seconds > 0) {
    const remain = Math.max(0, guard.retry_after_seconds - Math.floor((Date.now() - nowTs) / 1000) * 0);
    const mins = Math.floor(guard.retry_after_seconds / 60);
    const secs = Math.round(guard.retry_after_seconds % 60);
    retryText = `Locked: try again in ${mins} min ${secs} s`;
  }

  return (
    <div className="result">
      <span className={`badge ${summary.cls}`} style={{ marginBottom: "0.5rem", display: "inline-block" }}>
        {summary.text}
      </span>

      <table style={{ borderCollapse: "collapse", width: "100%", fontSize: "0.9rem" }}>
        <tbody>
          <tr>
            <td style={{ padding: "0.35rem 0.5rem", color: "#555" }}>Recent failed sign-ins</td>
            <td style={{ padding: "0.35rem 0.5rem" }}>
              <strong>{guard.score.toFixed(1)}</strong> (weighting fades over time)
            </td>
          </tr>
          <tr style={{ background: "#fafafa" }}>
            <td style={{ padding: "0.35rem 0.5rem", color: "#555" }}>How fast attempts are coming in</td>
            <td style={{ padding: "0.35rem 0.5rem" }}>
              <strong>{guard.rapid_attempts ? "Unusually fast" : "Normal"}</strong>
            </td>
          </tr>
          <tr>
            <td style={{ padding: "0.35rem 0.5rem", color: "#555" }}>Wait before next attempt</td>
            <td style={{ padding: "0.35rem 0.5rem" }}>
              <strong>{locked ? retryText : (guard.delay_seconds > 0 ? `${Math.round(guard.delay_seconds)} second(s)` : "No wait")}</strong>
            </td>
          </tr>
          <tr style={{ background: "#fafafa" }}>
            <td style={{ padding: "0.35rem 0.5rem", color: "#555" }}>Account status</td>
            <td style={{ padding: "0.35rem 0.5rem" }}>
              <strong>{locked ? retryText : "Open"}</strong>
            </td>
          </tr>
          <tr>
            <td style={{ padding: "0.35rem 0.5rem", color: "#555" }}>Failed sign-ins in the last hour</td>
            <td style={{ padding: "0.35rem 0.5rem" }}>
              <strong>{Math.round(guard.load_attempt_min)}</strong>
            </td>
          </tr>
        </tbody>
      </table>

      <HowDoesThisWork />

      <button className="btn secondary" style={{ marginTop: "0.6rem" }} onClick={refresh}>
        Refresh
      </button>
    </div>
  );
}

/** Collapsed plain-language explanation; mentions numerical methods, no lab numbers. */
function HowDoesThisWork() {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ marginTop: "0.6rem", fontSize: "0.85rem" }}>
      <button type="button" onClick={() => setOpen(!open)}
              style={{ background: "none", border: "none", color: "#0f3460",
                       textDecoration: "underline", cursor: "pointer", padding: 0 }}>
        {open ? "Hide" : "How does this work?"}
      </button>
      {open && (
        <p style={{ marginTop: "0.4rem", color: "#555" }}>
          Each failed sign-in adds a penalty that fades away over a few minutes.
          When the penalties build up, we briefly pause sign-in attempts. The timing
          is worked out with simple numerical methods, so the wait you see is exact.
        </p>
      )}
    </div>
  );
}

// ── Page entry ────────────────────────────────────────────────────────────────

export default function Auth() {
  const { token, username, logout } = useAuth();

  // Signed in: guard summary + sign-out.
  if (token) {
    return (
      <div className="card" style={{ maxWidth: "560px", margin: "0 auto" }}>
        <h2>Your account</h2>
        <p>Signed in as <strong>{username}</strong>.</p>
        <GuardSummary token={token} />
        <button className="btn" style={{ marginTop: "1rem" }} onClick={logout}>
          Log out
        </button>
      </div>
    );
  }

  // Signed out: centred two-column card.
  return (
    <div className="card account-card">
      <div className="account-pitch">
        <h2>Welcome to SmartPark</h2>
        <p className="help">A free account lets you:</p>
        <ul style={{ paddingLeft: "1.1rem", color: "#444", lineHeight: 1.7 }}>
          <li>Ask the assistant about any car park</li>
          <li>Get plain answers about busy times</li>
          <li>Find out when a car park will fill</li>
        </ul>
        <p className="hint">Everything else on this site works without an account.</p>
      </div>
      <div className="account-form">
        <SignInForm />
      </div>
    </div>
  );
}
