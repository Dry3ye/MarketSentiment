import { useStore } from "../store";
import { toLocalTime } from "../utils";

export function EventsPanel() {
  const events = useStore((s) => s.events);
  return (
    <div>
      <div className="text-sm font-semibold mb-2">Economic calendar</div>
      {events.length === 0 && <div className="text-xs text-slate-500">No events yet.</div>}
      <table className="w-full text-xs">
        <thead className="text-slate-500">
          <tr className="text-left">
            <th className="py-1">Event</th>
            <th>Time</th>
            <th>Forecast</th>
            <th>Actual</th>
            <th>Surprise (z)</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e, i) => (
            <tr key={`${e.name}-${i}`} className="border-t border-slate-800">
              <td className="py-1">{e.name}</td>
              <td>{toLocalTime(e.scheduled_at)}</td>
              <td>{e.forecast ?? "—"}</td>
              <td>{e.actual ?? "—"}</td>
              <td className={e.surprise_z && e.surprise_z > 0 ? "text-red-300" : e.surprise_z ? "text-emerald-300" : "text-slate-400"}>
                {e.surprise_z !== undefined ? e.surprise_z.toFixed(1) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
