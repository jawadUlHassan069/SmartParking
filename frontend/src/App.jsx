/**
 * App.jsx — root component
 *
 * Renders the tab bar and the active tab.
 * Tabs: Calculator | Facilities | Forecast | Assistant
 */

import { useState } from "react";
import "./App.css";

import Calculator from "./tabs/Calculator";
import Facilities from "./tabs/Facilities";
import Forecast   from "./tabs/Forecast";
import Assistant  from "./tabs/Assistant";

const TABS = [
  { id: "calculator", label: "Calculator",  Component: Calculator },
  { id: "facilities", label: "Facilities",  Component: Facilities },
  { id: "forecast",   label: "Forecast",    Component: Forecast   },
  { id: "assistant",  label: "Assistant",   Component: Assistant  },
];

export default function App() {
  const [activeTab, setActiveTab] = useState("calculator");
  const { Component } = TABS.find((t) => t.id === activeTab);

  return (
    <>
      <header>SmartPark</header>
      <nav>
        {TABS.map((t) => (
          <button
            key={t.id}
            className={activeTab === t.id ? "active" : ""}
            onClick={() => setActiveTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>
      <main>
        <Component />
      </main>
    </>
  );
}
