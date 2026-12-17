import { useStore } from "../store";
import { fmtNum } from "../utils";

export function AccuracyPanel() {
  const replay = useStore((s) => s.replay);
  if (!replay) {
    // In live mode outcomes accumulate over time; show the honesty note.
    return (
      <div className="text-xs text-slate-400">
        Accuracy builds up over time as price outcomes resolve. (Not available in this demo snapshot.)
      </div>
    );
  }
  return (
    <div className="text-xs text-slate-400">
      Replay backtest: outcomes are computed post-hoc from the recorded session and become available once the
      replay reaches its end. No fabricated win-rate is shown.
    </div>
  );
}
