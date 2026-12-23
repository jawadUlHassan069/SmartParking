/**
 * AuthContext.jsx
 *
 * One shared state container for the whole app:
 *   - the JWT token and login/logout actions
 *   - the active tab (so any tab can switch tabs, e.g. "go to Assistant")
 *   - chatDraft: a pre-filled question for the Assistant, set by other tabs
 *
 * TOKEN STORAGE TRADE-OFF (corrected):
 *   Keeping the token in React state (memory) means it is NOT persisted to
 *   browser storage — localStorage/sessionStorage stay empty, so data leaks
 *   via storage or via a refresh are avoided, and the token is lost on page
 *   refresh (the user must log in again). However, it is NOT immune to
 *   script injection: any script running in the page can still read React
 *   state through the DOM/devtools or by hooking fetch. Memory storage
 *   reduces exposure compared to localStorage; it does not remove it.
 */

import { createContext, useContext, useState } from "react";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken]     = useState(null);  // JWT string or null
  const [username, setUsername] = useState(null);

  // Which tab is shown. Kept here so any tab can navigate.
  const [activeTab, setActiveTab] = useState("facilities");

  // A question another tab wants pre-filled in the Assistant chat input.
  // Never sent automatically — the user still presses Send.
  const [chatDraft, setChatDraft] = useState("");

  // A reading the slot view wants opened in the Forecast tab:
  // { facilityId, day, asOf } or null.
  const [forecastFor, setForecastFor] = useState(null);

  function login(accessToken, user) {
    setToken(accessToken);
    setUsername(user);
  }

  function logout() {
    setToken(null);
    setUsername(null);
  }

  /** Pre-fill a question in the Assistant and switch to that tab. */
  function askAssistant(question) {
    setChatDraft(question);
    setActiveTab("assistant");
  }

  /** Open the Forecast tab starting from one reading. */
  function openForecast(start) {
    setForecastFor(start);
    setActiveTab("forecast");
  }

  return (
    <AuthContext.Provider value={{
      token, username, login, logout,
      activeTab, setActiveTab, chatDraft, setChatDraft, askAssistant,
      forecastFor, setForecastFor, openForecast,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
