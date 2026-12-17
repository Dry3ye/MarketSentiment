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
        const mocked = s.mocked === true;
        const stale = s.fresh === false && !mocked;
        const status = mocked ? "blocked" : stale ? "stale" : "live";
        const color = mocked
          ? "text-amber-300 border-amber-500/40"
          : stale
          ? "text-red-300 border-red-500/40"
          : "text-emerald-300 border-emerald-500/40";
        const label = mocked
          ? `${KIND_TEXT[s.type] ?? s.type}: blocked`
          : stale
          ? `${KIND_TEXT[s.type] ?? s.type}: stale`
          : `${KIND_TEXT[s.type] ?? s.type}: live`;
        return (
          <span key={s.id} title={s.note} className={`text-xs border rounded px-2 py-0.5 ${color}`}>
            {label}
            {s.note ? <span className="opacity-70"> · {s.note}</span> : null}
          </span>
        );
      })}
    </div>
  );
}
