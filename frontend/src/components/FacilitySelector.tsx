import { useState } from "react";
import type { Facility } from "../types";

interface FacilitySelectorProps {
  facilities: Facility[];
  selected: Facility | null;
  onSelect: (id: number) => void;
  onCreate: (name: string, location: string, coolingMw: number) => Promise<boolean>;
}

export function FacilitySelector({ facilities, selected, onSelect, onCreate }: FacilitySelectorProps) {
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [capacity, setCapacity] = useState("100");
  const [pending, setPending] = useState(false);

  async function handleCreate() {
    if (pending || name.trim().length < 2 || location.trim().length < 2) return;
    setPending(true);
    const ok = await onCreate(name.trim(), location.trim(), Number(capacity) || 100);
    setPending(false);
    setCreating(false);
    if (ok) {
      setName("");
      setLocation("");
      setCapacity("100");
    }
  }

  return (
    <div className="facility-selector">
      <select
        aria-label="Facility"
        value={selected?.id ?? ""}
        disabled={facilities.length === 0}
        onChange={(event) => onSelect(Number(event.target.value))}
      >
        {facilities.map((facility) => (
          <option key={facility.id} value={facility.id}>
            {facility.name} · {facility.location}
          </option>
        ))}
      </select>
      {creating ? (
        <div className="facility-create">
          <input
            placeholder="Name (e.g. DC-PUN-02)"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={120}
          />
          <input
            placeholder="Location"
            value={location}
            onChange={(event) => setLocation(event.target.value)}
            maxLength={120}
          />
          <input
            type="number"
            min={1}
            placeholder="Cooling MW"
            value={capacity}
            onChange={(event) => setCapacity(event.target.value)}
          />
          <button className="model-retrain-btn" onClick={() => void handleCreate()} disabled={pending}>
            {pending ? "creating…" : "Add"}
          </button>
          <button className="model-retrain-btn" onClick={() => setCreating(false)} disabled={pending}>
            Cancel
          </button>
        </div>
      ) : (
        <button className="model-retrain-btn" onClick={() => setCreating(true)} title="Add a facility">
          +
        </button>
      )}
    </div>
  );
}