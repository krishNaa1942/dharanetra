interface WindowSelectorProps {
  value: number;
  onChange: (minutes: number) => void;
}

const OPTIONS: { minutes: number; label: string }[] = [
  { minutes: 60, label: "1 h" },
  { minutes: 360, label: "6 h" },
  { minutes: 1440, label: "24 h" },
];

export function WindowSelector({ value, onChange }: WindowSelectorProps) {
  return (
    <label className="window-select">
      <span className="window-select-label">Window</span>
      <select value={value} onChange={(event) => onChange(Number(event.target.value))}>
        {OPTIONS.map((option) => (
          <option key={option.minutes} value={option.minutes}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}
