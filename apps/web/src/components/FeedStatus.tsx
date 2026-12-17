import { useStore } from "../store";

const KIND_TEXT: Record<string, string> = {
  news: "News",
  calendar: "Calendar",
  prices: "Prices",
  replay: "Replay file",
  filings: "Filings",
  geo: "Geo",
  positioning: "Positioning",
};

// Discloses missing / stale / mocked feeds (brief: UI must say so).
export function FeedStatus() {
  const sources = useStore((s) => s.sources);
  if (sources.length === 0) {
    return (
      <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded p-2">
        No data sources active — nothing is being ingested.
      </div>
    );
  }
  return (
    <div className="flex flex-wrap gap-2">
      {sources.map((s) => {
        const stale = s.fresh === false;
        const mocked = s.mocked === true;
        const status = mocked ? "simulated" : stale ? "stale" : "live";
        const color = mocked
          ? "text-amber-300 border-amber-500/40"
          : stale
          ? "text-red-300 border-red-500/40"
          : "text-emerald-300 border-emerald-500/40";
        return (
          <span key={s.id} className={`text-xs border rounded px-2 py-0.5 ${color}`}>
            {KIND_TEXT[s.type] ?? s.type}: {status}
          </span>
        );
      })}
    </div>
  );
}
