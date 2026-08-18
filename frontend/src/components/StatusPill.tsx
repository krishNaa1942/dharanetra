import { useEffect, useState } from "react";

interface StatusPillProps {
  apiDown: boolean;
  streaming: boolean;
  loading: boolean;
  updatedAt: number | null;
}

export function StatusPill({ apiDown, streaming, loading, updatedAt }: StatusPillProps) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const handle = window.setInterval(() => setNow(Date.now()), 5_000);
    return () => window.clearInterval(handle);
  }, []);

  const staleSeconds = updatedAt === null ? null : Math.round((now - updatedAt) / 1000);
  const apiTone = apiDown ? "down" : "ok";
  const streamTone =
    !streaming && !loading && !apiDown && updatedAt !== null ? "warn" : streaming ? "ok" : "down";

  return (
    <div className="status-pills">
      <span className={`status-pill ${apiTone}`} title={apiDown ? "API unreachable — retrying with backoff" : "API reachable"}>
        <span className="status-dot" />
        API {apiDown ? "down" : "live"}
      </span>
      <span
        className={`status-pill ${streamTone}`}
        title={
          updatedAt === null
            ? "No telemetry received yet — start the sensor simulator"
            : apiDown
              ? "API unreachable"
              : streaming
                ? "Simulator streaming telemetry"
                : `Last telemetry ${staleSeconds}s ago — simulator stalled`
        }
      >
        <span className="status-dot" />
        {updatedAt === null ? "waiting" : streaming ? "streaming" : "stalled"}
      </span>
    </div>
  );
}