import { useMemo, useState } from "react";
import { EVENT_LABELS } from "../glossary";
import type { WaterEvent } from "../types";
import { UpdatedAgo } from "./UpdatedAgo";

const EVENT_TONES: Record<string, string> = {
  WATER_REUSED: "green",
  RO_TREATMENT: "amber",
  ZLD: "amber",
  DISCHARGE: "red",
  BLOWDOWN: "blue",
  FRESHWATER_INTAKE: "blue",
  STP_WATER_RECEIVED: "green",
};

function eventLabel(type: string): string {
  return EVENT_LABELS[type]?.label ?? type;
}

function relativeTime(timestamp: string): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return timestamp;
  const seconds = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return date.toLocaleString([], { hour12: false });
}

function downloadCsv(events: WaterEvent[]) {
  const header = "event_type,timestamp,volume_l,status";
  const rows = events
    .map((event) =>
      [event.event_type, event.timestamp, event.volume ?? "", event.status].join(","),
    )
    .join("\n");
  const blob = new Blob([`${header}\n${rows}`], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "dharanetra-events.csv";
  anchor.click();
  URL.revokeObjectURL(url);
}

export function EventsPanel({ events, updatedAt }: { events: WaterEvent[]; updatedAt: number | null }) {
  const [filter, setFilter] = useState<string | null>(null);

  const types = useMemo(
    () => Array.from(new Set(events.map((event) => event.event_type))).sort(),
    [events],
  );
  const shown = filter ? events.filter((event) => event.event_type === filter) : events;

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title-group">
          Event ledger — everything the plant did, in plain language
          <span className="panel-sub">
            Traceable and time-stamped: reuse, treatment, blowdown, discharges.
          </span>
        </span>
        <span className="events-tools">
          <UpdatedAgo at={updatedAt} label={`${events.length} events`} />
          {events.length > 0 && (
            <button className="btn-evaluate" onClick={() => downloadCsv(events)}>
              Export CSV
            </button>
          )}
        </span>
      </div>
      {types.length > 1 && (
        <div className="filter-chips">
          <button
            className={filter === null ? "chip-filter chip-active" : "chip-filter"}
            onClick={() => setFilter(null)}
          >
            All
          </button>
          {types.map((type) => (
            <button
              key={type}
              className={filter === type ? "chip-filter chip-active" : "chip-filter"}
              onClick={() => setFilter(type)}
            >
              {eventLabel(type)}
            </button>
          ))}
        </div>
      )}
      <div className="timeline">
        {events.length === 0 && (
          <p className="empty-hint">
            No events yet. Events appear automatically when the decision engine runs — or post one
            through the API.
          </p>
        )}
        {shown.length === 0 && events.length > 0 && (
          <p className="reason">No {eventLabel(filter ?? "")} events in the current window.</p>
        )}
        {shown.map((event) => {
          const info = EVENT_LABELS[event.event_type];
          return (
            <div key={event.id} className="timeline-item">
              <span className={`dot dot-${EVENT_TONES[event.event_type] ?? "default"}`} />
              <div className="timeline-body">
                <div className="timeline-row">
                  <span className="timeline-type" title={info?.detail ?? event.event_type}>
                    {eventLabel(event.event_type)}
                  </span>
                  <span className="timeline-time" title={new Date(event.timestamp).toLocaleString([], { hour12: false })}>
                    {relativeTime(event.timestamp)}
                  </span>
                </div>
                <div className="timeline-meta">
                  {event.volume != null ? `${event.volume} L · ` : ""}
                  {info?.detail ?? event.status}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
