import { useEffect, useState } from "react";

export function UpdatedAgo({ at, label }: { at: number | null; label?: string }) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const handle = window.setInterval(() => setNow(Date.now()), 5_000);
    return () => window.clearInterval(handle);
  }, []);

  if (at === null) return <span className="panel-sub">waiting for data…</span>;

  const seconds = Math.max(0, Math.round((now - at) / 1000));
  const text =
    seconds < 5 ? "just now" : seconds < 60 ? `${seconds}s ago` : `${Math.round(seconds / 60)}m ago`;

  return <span className="panel-sub">{label ? `${label} · ` : ""}updated {text}</span>;
}