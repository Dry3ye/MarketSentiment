import { useStore } from "../store";
import { fmtNum, toLocalTime } from "../utils";

// CFTC Equities · leveraged funds | Gold · managed money positioning, surfaced as CONTEXT ONLY (brief §4).
// This is the score the specs are leaning on, not a directional forecast.
export function PositioningPanel() {
  const positioning = useStore((s) => s.positioning);

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-lg p-3">
      <div className="flex items-center justify-between mb-2">
        <div className="text-sm font-semibold">
          CFTC positioning (context only)
        </div>
        <span className="text-[10px] uppercase tracking-wide text-slate-500">
          Equities · leveraged funds | Gold · managed money
        </span>
      </div>
      {positioning.length === 0 ? (
        <div className="text-xs text-slate-500">
          No CFTC positioning loaded. In live mode this populates when the cftc
          source provides a COT line.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {positioning.map((p) => {
            const lean =
              p.lean === "long" || p.lean === "short" ? p.lean : "flat";
            const color =
              lean === "long"
                ? "text-emerald-300"
                : lean === "short"
                  ? "text-red-300"
                  : "text-slate-400";
            const arrow = lean === "long" ? "▲" : lean === "short" ? "▼" : "■";
            return (
              <div
                key={p.instrument}
                className="border border-slate-800 rounded p-2"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{p.instrument}</span>
                  <span className={`text-xs ${color}`}>
                    {arrow} {lean} {p.net_contracts >= 0 ? "+" : ""}
                    {fmtNum(p.net_contracts, 0)}
                  </span>
                </div>
                <div className="text-[11px] text-slate-500 mt-0.5">
                  {p.net_pct !== undefined && p.net_pct !== null
                    ? `net ${fmtNum(p.net_pct * 100, 1)}% of OI`
                    : "net contracts"}
                  {p.as_of ? ` · ${p.as_of.slice(0, 10)}` : ""}
                </div>
                <div className="text-[10px] text-slate-600 mt-0.5">
                  context only — not a forecast
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
