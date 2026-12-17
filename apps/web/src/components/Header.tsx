import { useStore } from "../store";
import { toLocalTime } from "../utils";

export function Header() {
  const replay = useStore((s) => s.replay);
  const connected = useStore((s) => s.connected);
  const regime = useStore((s) => s.regime);
  const mode = replay ? "replay" : "live";
  return (
    <header className="flex items-center justify-between px-4 py-3 border-b border-slate-800 bg-slate-900">
      <div className="flex items-center gap-3">
        <h1 className="text-lg font-bold tracking-tight">Market Sentiment Engine</h1>
        <span
          className={`text-xs px-2 py-0.5 rounded ${
            mode === "replay" ? "bg-amber-500/20 text-amber-300" : "bg-emerald-500/20 text-emerald-300"
          }`}
        >
          {mode.toUpperCase()}
        </span>
        {regime && <span className="text-xs text-slate-400">{regime.replace("_", " ")}</span>}
      </div>
      <div className="flex items-center gap-4 text-xs text-slate-400">
        <div className="flex items-center gap-1.5">
          <span
            className={`inline-block w-2 h-2 rounded-full ${
              connected ? "bg-emerald-400" : "bg-red-500"
            }`}
          />
          {connected ? "live feed" : "disconnected"}
        </div>
      </div>
    </header>
  );
}
