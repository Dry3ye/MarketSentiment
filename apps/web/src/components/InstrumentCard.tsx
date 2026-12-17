import { useStore } from "../store";
import { confidenceWord, fmtNum, labelColor, labelText, scoreColor } from "../utils";
import type { Snapshot } from "../api/types";

const HORIZON_ORDER = ["intraday", "session", "multi_day"];

function SnapshotRow({ snap }: { snap: Snapshot }) {
  return (
    <div className="border-t border-slate-800 pt-2 mt-2">
      <div className="flex items-center justify-between">
        <span className="text-xs uppercase tracking-wide text-slate-400">{snap.horizon.replace("_", " ")}</span>
        <span className={`font-semibold ${labelColor(snap.label)}`}>{labelText(snap.label)}</span>
      </div>
      <div className="flex items-center justify-between text-xs text-slate-400 mt-0.5">
        <span>
          score <span className={scoreColor(snap.score)}>{fmtNum(snap.score, 0)}</span>
        </span>
        <span>conviction {fmtNum(snap.conviction * 100, 0)}% ({confidenceWord(snap.conviction)})</span>
        {snap.uncalibrated && <span className="text-amber-400">uncalibrated</span>}
      </div>
      {snap.top_contributors?.length > 0 && (
        <ul className="mt-1 text-[11px] text-slate-500 list-disc list-inside">
          {snap.top_contributors.slice(0, 3).map((c) => (
            <li key={c.story_id} title={c.reasoning}>
              {c.headline.slice(0, 60)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function InstrumentCard({ symbol }: { symbol: string }) {
  const inst = useStore((s) => s.instruments[symbol]);
  const snaps = inst?.snapshots ?? [];
  const em = inst?.expected_move as
    | { expected_abs_move_pct?: number; expected_abs_move_points?: number; annualized_vol_pct?: number }
    | undefined;

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-lg p-3 flex flex-col">
      <div className="flex items-baseline justify-between">
        <span className="text-xl font-bold">{symbol}</span>
        <span className="text-sm text-slate-300">{inst?.price !== undefined ? fmtNum(inst.price, 2) : "—"}</span>
      </div>
      <div className="text-[11px] text-slate-400 mt-0.5">{inst?.regime ?? "regime: —"}</div>
      {em && (
        <div className="text-[11px] text-slate-400 mt-0.5">
          exp. move ±{fmtNum(em.expected_abs_move_pct, 2)}% ({fmtNum(em.expected_abs_move_points, 0)} pts)
          · IV {fmtNum(em.annualized_vol_pct, 0)}%
        </div>
      )}
      <div className="mt-1">
        {snaps.length === 0 && <div className="text-xs text-slate-500">no signal yet</div>}
        {HORIZON_ORDER.map((h) => {
          const snap = snaps.find((s) => s.horizon === h);
          return snap ? <SnapshotRow key={h} snap={snap} /> : null;
        })}
      </div>
    </div>
  );
}
