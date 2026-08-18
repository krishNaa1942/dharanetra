import { useState } from "react";
import type { RetrainResponse } from "../types";

interface RetrainControlProps {
  onRetrain: () => Promise<RetrainResponse | null>;
}

export function RetrainControl({ onRetrain }: RetrainControlProps) {
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function handleRetrain() {
    if (pending) return;
    setPending(true);
    setMessage(null);
    const result = await onRetrain();
    setPending(false);
    if (result) {
      const action = result.promoted ? "promoted" : "kept";
      setMessage({ ok: true, text: `${action} ${result.model_version} — ${result.reason}` });
    } else {
      setMessage({
        ok: false,
        text: "retrain failed — needs 500+ telemetry rows with ambient weather",
      });
    }
    window.setTimeout(() => setMessage(null), 8_000);
  }

  return (
    <div className="scenario-control">
      <button
        className="model-retrain-btn"
        onClick={() => void handleRetrain()}
        disabled={pending}
      >
        {pending ? "training…" : "Retrain model"}
      </button>
      {message && (
        <span
          className={`scenario-status ${message.ok ? "scenario-ok" : "scenario-err"}`}
          title={message.text}
        >
          {message.text.length > 70 ? `${message.text.slice(0, 70)}…` : message.text}
        </span>
      )}
    </div>
  );
}