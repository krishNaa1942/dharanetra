import type { AttentionItem, Verdict } from "../verdict";

interface AtAGlanceProps {
  verdict: Verdict;
  items: AttentionItem[];
  onNavigate: (tab: string) => void;
}

const LEVEL_CONFIG: Record<string, { label: string; icon: string }> = {
  "all-good": { label: "ALL GOOD",       icon: "✦" },
  caution:    { label: "CAUTION",        icon: "◈" },
  action:     { label: "ACTION NEEDED",  icon: "⬡" },
  offline:    { label: "OFFLINE",        icon: "◌" },
};

const SEVERITY_ICON: Record<string, string> = {
  action:  "⚠",
  caution: "◈",
};

export function AtAGlance({ verdict, items, onNavigate }: AtAGlanceProps) {
  const cfg = LEVEL_CONFIG[verdict.level] ?? LEVEL_CONFIG["offline"];

  return (
    <div className="panel panel-wide">
      <div
        className={`at-a-glance level-${verdict.level}`}
        role="status"
        aria-live="polite"
      >
        <div className="at-glance-badge">
          <span className="at-glance-badge-dot" />
          {cfg.icon}&nbsp;&nbsp;{cfg.label}
        </div>

        <div className="at-glance-body">
          <div className="at-glance-title">{verdict.title}</div>
          <div className="at-glance-detail">{verdict.detail}</div>
          <div className="at-glance-action">
            {verdict.action}
            {verdict.target && (
              <button
                className="at-glance-go"
                onClick={() => onNavigate(verdict.target as string)}
              >
                Open {verdict.target} →
              </button>
            )}
          </div>
        </div>
      </div>

      {items.length > 0 && (
        <ul className="attention-list">
          {items.map((item) => (
            <li
              key={item.id}
              className={`attention-item attention-${item.severity}`}
            >
              <span className="attention-icon" aria-hidden="true">
                {SEVERITY_ICON[item.severity] ?? "•"}
              </span>
              <span className="attention-text">{item.text}</span>
              <button
                className="attention-go"
                onClick={() => onNavigate(item.target)}
              >
                {item.target} →
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
