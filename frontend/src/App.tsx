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

const TABS = ["Command Center", "Digital Twin", "AI Forecast", "Water Quality", "Events", "Impact"] as const;

export default function App() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Command Center");
  const data = useDharanetraData();

  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>DHARANETRA</h1>
          <div className="app-sub">
            AI wastewater-to-cooling intelligence · {data.facility?.location ?? "…"} ·{" "}
            {data.facility?.name ?? "no facility"}
          </div>
        </div>
        <div className="header-right">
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
          <nav className="tabs" aria-label="Dashboard views">
            {TABS.map((name) => (
              <button
                key={name}
                className={`tab ${tab === name ? "tab-active" : ""}`}
                onClick={() => setTab(name)}
                aria-pressed={tab === name}
              >
                {name}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main>
        <ErrorBoundary>
          {tab === "Command Center" && (
            <CommandCenter data={data} onNavigate={(target) => setTab(target as (typeof TABS)[number])} />
          )}
          {tab === "Digital Twin" && <DigitalTwin data={data} />}
          {tab === "AI Forecast" && <ForecastPanel data={data} />}
          {tab === "Water Quality" && <QualityPanel data={data} />}
          {tab === "Events" && <EventsPanel events={data.events} updatedAt={data.updatedAt.events} />}
          {tab === "Impact" && <ImpactPanel data={data} />}
        </ErrorBoundary>
      </main>

      <footer className="app-footer">
        Prototype thresholds — scores and decisions are not regulatory standards. All metrics are
        measured from the live simulation.
      </footer>
    </div>
  );
}