import { useState } from "react";
import { SCENARIOS } from "../types";
import { SCENARIO_LABELS } from "../glossary";

interface ScenarioControlProps {
  current: string | null;
  onChange: (scenario: string) => Promise<boolean>;
}

export function ScenarioControl({ current, onChange }: ScenarioControlProps) {
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const selected = SCENARIOS.find((scenario) => scenario.name === current);

  async function handleChange(name: string) {
    if (pending || name === current) return;
    setPending(true);
    setMessage(null);
    const ok = await onChange(name);
    setPending(false);
    setMessage(
      ok
        ? { ok: true, text: "Applied — the simulated plant now runs this situation." }
        : {
            ok: false,
            text: "Switch failed — scenario control needs the simulator to be connected.",
          },
    );
    window.setTimeout(() => setMessage(null), 6_000);
  }

  return (
    <div className="scenario-panel">
      <div className="scenario-control">
        <label className="scenario-label" htmlFor="scenario-select">
          Simulate a situation
        </label>
        <select
          id="scenario-select"
          value={current ?? "NORMAL"}
          disabled={pending}
          onChange={(event) => void handleChange(event.target.value)}
        >
          {SCENARIOS.map((scenario) => (
            <option key={scenario.name} value={scenario.name}>
              {SCENARIO_LABELS[scenario.name] ?? scenario.name.replaceAll("_", " ")}
            </option>
          ))}
        </select>
        <span
          className={`scenario-status ${pending ? "scenario-pending" : ""} ${message ? (message.ok ? "scenario-ok" : "scenario-err") : "scenario-idle"}`}
        >
          {pending ? "applying…" : message ? message.text : "applied when the simulator is connected"}
        </span>
      </div>
      {selected && (
        <p className="scenario-hint" title={selected.description}>
          {selected.description}
        </p>
      )}
    </div>
  );
}