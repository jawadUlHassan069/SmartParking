/**
 * App.jsx — root component
 *
 * One merged top bar: title on the left, tabs beside it, and the account
 * area on the right (a single "Sign in" button when logged out, or an
 * avatar circle with the user's initial and a small menu when logged in).
 * AuthProvider holds token, activeTab and the assistant draft.
 */

import "./App.css";
import { useState } from "react";

import Calculator from "./tabs/Calculator";
import Facilities from "./tabs/Facilities";
import Forecast   from "./tabs/Forecast";
import Assistant  from "./tabs/Assistant";
import Auth       from "./tabs/Auth";

import { AuthProvider, useAuth } from "./AuthContext";

const TABS = [
  { id: "facilities", label: "Car parks",  Component: Facilities },
  { id: "forecast",   label: "Forecast",   Component: Forecast   },
  { id: "calculator", label: "Calculator", Component: Calculator },
  { id: "assistant",  label: "Assistant",  Component: Assistant  },
  { id: "auth",       label: "Account",     Component: Auth       },
];

/** Right-hand account area. */
function AccountArea() {
  const { username, setActiveTab, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  if (!username) {
    return (
      <button className="btn header-btn" onClick={() => setActiveTab("auth")}>
        Sign in
      </button>
    );
  }

  const initial = username.charAt(0).toUpperCase();

  return (
    <div className="account-area">
      <button className="avatar" onClick={() => setMenuOpen(!menuOpen)}
              title={`Signed in as ${username}`}>
        {initial}
      </button>
      {menuOpen && (
        <>
          {/* Click-away layer so the menu closes when tapping elsewhere. */}
          <div className="menu-backdrop" onClick={() => setMenuOpen(false)} />
          <div className="menu">
            <div className="menu-name">{username}</div>
            <button onClick={() => { setActiveTab("auth"); setMenuOpen(false); }}>
              Account
            </button>
            <button onClick={() => { logout(); setMenuOpen(false); }}>
              Log out
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function TabbedApp() {
  const { activeTab, setActiveTab } = useAuth();
  const { Component } = TABS.find((t) => t.id === activeTab) || TABS[0];

  return (
    <>
      <header className="topbar">
        <span className="brand"><span className="brand-sign" aria-hidden="true">P</span>SmartPark</span>
        <nav>
          {TABS.map((t) => (
            <button
              key={t.id}
              className={activeTab === t.id ? "active" : ""}
              aria-current={activeTab === t.id ? "page" : undefined}
              onClick={() => setActiveTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
        <AccountArea />
      </header>
      <main>
        <Component />
      </main>
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <TabbedApp />
    </AuthProvider>
  );
}
