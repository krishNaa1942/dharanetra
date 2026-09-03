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
      const action = result.promoted ? "✓ Promoted" : "→ Kept";
      setMessage({ ok: result.promoted, text: `${action}: ${result.model_version} — ${result.reason}` });
    } else {
      setMessage({
        ok: false,
        text: "Retrain failed — needs 500+ rows with ambient weather.",
      });
    }
    window.setTimeout(() => setMessage(null), 10_000);
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <button
        className="btn-evaluate"
        style={{ alignSelf: "flex-start", display: "flex", alignItems: "center", gap: 7 }}
        onClick={() => void handleRetrain()}
        disabled={pending}
      >
        {pending ? (
          <>
            <span style={{ display: "inline-block", animation: "spin 1s linear infinite", fontSize: 13 }}>⟳</span>
            Training…
          </>
        ) : (
          <>⬡ Retrain model</>
        )}
      </button>

      {message && (
        <div
          style={{
            background: message.ok ? "var(--ok-dim)" : "var(--danger-dim)",
            border: `1px solid ${message.ok ? "rgba(52,211,153,0.3)" : "rgba(248,113,113,0.3)"}`,
            borderRadius: 8,
            padding: "8px 12px",
            fontSize: 11,
            color: message.ok ? "var(--ok)" : "var(--danger)",
            lineHeight: 1.5,
          }}
          role="status"
        >
          {message.text}
        </div>
      )}

      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
      `}</style>
    </div>
  );
}