import { GLOSSARY } from "../glossary";

interface TipProps {
  term: string;
}

export function Tip({ term }: TipProps) {
  const text = GLOSSARY[term];
  if (!text) return null;
  return (
    <span className="tip" tabIndex={0} role="note" aria-label={`${term}: ${text}`}>
      <span className="tip-icon" aria-hidden="true">
        i
      </span>
      <span className="tip-bubble">{text}</span>
    </span>
  );
}
