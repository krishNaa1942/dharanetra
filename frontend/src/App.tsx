import { useState } from "react";
import { CommandCenter } from "./components/CommandCenter";
import { DigitalTwin } from "./components/DigitalTwin";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EventsPanel } from "./components/EventsPanel";
import { FacilitySelector } from "./components/FacilitySelector";
import { ForecastPanel } from "./components/ForecastPanel";
import { ImpactPanel } from "./components/ImpactPanel";
import { QualityPanel } from "./components/QualityPanel";
import { StatusPill } from "./components/StatusPill";
import { useDharanetraData } from "./useDharanetraData";

const TABS = [
  { name: "Command Center", icon: "⊞" },
  { name: "Digital Twin",   icon: "◈" },
  { name: "AI Forecast",    icon: "∿" },
  { name: "Water Quality",  icon: "◉" },
  { name: "Events",         icon: "≡" },
  { name: "Impact",         icon: "⬡" },
] as const;

type TabName = (typeof TABS)[number]["name"];

export default function App() {
  const [tab, setTab] = useState<TabName>("Command Center");
  const data = useDharanetraData();

  return (
    <>
      {/* Animated background orbs */}
      <div className="bg-orbs" aria-hidden="true">
        <div className="bg-orb-3" />
      </div>

      <div className="app">
        {/* ── Sticky Command Header ── */}
        <header className="app-header">
          <div className="brand">
            <div className="brand-icon" aria-hidden="true">
              <svg viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path
                  d="M10 2C7 7 5 10.5 5 13a5 5 0 0 0 10 0c0-2.5-2-6-5-11z"
                  fill="url(#drop-grad)"
                />
                <defs>
                  <linearGradient id="drop-grad" x1="10" y1="2" x2="10" y2="18" gradientUnits="userSpaceOnUse">
                    <stop offset="0%" stopColor="#67e8f9" />
                    <stop offset="100%" stopColor="#a78bfa" />
                  </linearGradient>
                </defs>
              </svg>
            </div>
            <div className="brand-text">
              <h1>DHARANETRA</h1>
              <div className="app-sub">
                AI wastewater-to-cooling intelligence ·{" "}
                {data.facility?.location ?? "…"} · {data.facility?.name ?? "no facility"}
              </div>
            </div>
          </div>

          <div className="header-right">
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", justifyContent: "flex-end" }}>
              <FacilitySelector
                facilities={data.facilities}
                selected={data.facility}
                onSelect={data.selectFacility}
                onCreate={data.createFacility}
              />
              <StatusPill
                apiDown={data.apiDown}
                streaming={data.streaming}
                loading={data.loading}
                updatedAt={data.updatedAt.sensor}
              />
            </div>

            <nav className="tabs" aria-label="Dashboard views">
              {TABS.map(({ name, icon }) => (
                <button
                  key={name}
                  className={`tab ${tab === name ? "tab-active" : ""}`}
                  onClick={() => setTab(name)}
                  aria-pressed={tab === name}
                >
                  <span className="tab-icon" aria-hidden="true">{icon}</span>
                  {name}
                </button>
              ))}
            </nav>
          </div>
        </header>

        {/* ── Main Content ── */}
        <main>
          <ErrorBoundary>
            {tab === "Command Center" && (
              <CommandCenter
                data={data}
                onNavigate={(target) => setTab(target as TabName)}
              />
            )}
            {tab === "Digital Twin"  && <DigitalTwin data={data} />}
            {tab === "AI Forecast"   && <ForecastPanel data={data} />}
            {tab === "Water Quality" && <QualityPanel data={data} />}
            {tab === "Events"        && (
              <EventsPanel events={data.events} updatedAt={data.updatedAt.events} />
            )}
            {tab === "Impact" && <ImpactPanel data={data} />}
          </ErrorBoundary>
        </main>

        <footer className="app-footer">
          Prototype thresholds — scores and decisions are not regulatory standards.
          All metrics are measured from the live simulation.
        </footer>
      </div>
    </>
  );
}