import type { SentimentLabel } from "./api/types";

export function labelColor(label?: SentimentLabel): string {
  if (!label || label === "not_yet") return "text-neutral";
  if (label.startsWith("strong_bull")) return "text-emerald-400";
  if (label.startsWith("bull")) return "text-emerald-300";
  if (label.startsWith("strong_bear")) return "text-red-400";
  if (label.startsWith("bear")) return "text-red-300";
  return "text-slate-400";
}

export function labelText(label?: SentimentLabel): string {
  switch (label) {
    case "mixed": return "Mixed";
    case "no_material_news": return "No signal";
    case "strong_bullish":
      return "Strong Bullish";
    case "bullish":
      return "Bullish";
    case "bearish":
      return "Bearish";
    case "strong_bearish":
      return "Strong Bearish";
    case "neutral":
      return "Neutral";
    case "not_yet":
      return "Awaiting signal";
    default:
      return "—";
  }
}

export function scoreColor(score: number): string {
  if (score > 5) return "text-emerald-400";
  if (score < -5) return "text-red-400";
  return "text-slate-400";
}

export function fmtNum(n?: number | null, digits = 1): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "—";
  return n.toFixed(digits);
}

// Convert a UTC ISO string to the browser's local time zone label (ET-relative
// note is shown in the UI separately; we just localize here).
export function toLocalTime(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function confidenceWord(conviction: number): string {
  if (conviction >= 0.75) return "High";
  if (conviction >= 0.45) return "Medium";
  if (conviction >= 0.2) return "Low";
  return "Very low";
}
