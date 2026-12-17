import { useStore } from "../store";
import { fmtNum } from "../utils";

export function AccuracyPanel() {
  const accuracy = useStore((s) => s.accuracy);
  const replay = useStore((s) => s.replay);

  if (!accuracy || accuracy.sample_size === 0) {
    // Honest default: never fabricate a win-rate.
    return (
      <div className="text-xs text-slate-400">
        {replay
          ? "Replay backtest: outcomes are computed post-hoc once the recorded session ends."
          : "No price outcomes have resolved yet — accuracy builds up as signals age. No fabricated win-rate is shown."}
      </div>
    );
  }

  const buckets = accuracy.by_score_bucket ?? {};
  const bucketKeys = Object.keys(buckets);

  return (
    <div className="text-xs text-slate-300 space-y-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span>
          samples <span className="font-semibold">{accuracy.sample_size}</span>
        </span>
        <span>
          hit-rate{" "}
          <span className="font-semibold">
            {accuracy.hit_rate === null || accuracy.hit_rate === undefined
              ? "—"
              : fmtNum(accuracy.hit_rate * 100, 0) + "%"}
          </span>
        </span>
        <span>
          avg |move| 15m{" "}
          <span className="font-semibold">
            {accuracy.avg_abs_return === null || accuracy.avg_abs_return === undefined
              ? "—"
              : fmtNum(accuracy.avg_abs_return * 100, 2) + "%"}
          </span>
        </span>
      </div>
      {bucketKeys.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-[11px] text-slate-400">
            <thead>
              <tr className="text-left text-slate-500">
                <th className="pr-3">score band</th>
                <th className="pr-3">n</th>
                <th className="pr-3">hit-rate</th>
                <th>avg |move|</th>
              </tr>
            </thead>
            <tbody>
              {bucketKeys.map((k) => {
                const b = buckets[k] as {
                  n?: number;
                  hit_rate?: number | null;
                  avg_abs_return?: number | null;
                };
                return (
                  <tr key={k} className="border-t border-slate-800">
                    <td className="pr-3 py-0.5">{k}</td>
                    <td className="pr-3">{b.n ?? "—"}</td>
                    <td className="pr-3">
                      {b.hit_rate === null || b.hit_rate === undefined
                        ? "—"
                        : fmtNum(b.hit_rate * 100, 0) + "%"}
                    </td>
                    <td>
                      {b.avg_abs_return === null || b.avg_abs_return === undefined
                        ? "—"
                        : fmtNum(b.avg_abs_return * 100, 2) + "%"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {accuracy.note && <div className="text-slate-500">{accuracy.note}</div>}
      <div className="text-slate-500">
        Forward-looking only: a signal is scored when recorded and resolved when the 15-minute window closes.
        Small samples are noisy — read with caution.
      </div>
    </div>
  );
}
