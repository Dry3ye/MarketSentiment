import { useStore } from "../store";
import { labelColor, labelText, toLocalTime } from "../utils";

const SYMBOL_LABEL: Record<string, string> = { NQ: "NQ", ES: "ES", GC: "GC" };

function storySentiment(story: ReturnedStory): { text: string; color: string } {
  const score = story.latest_score ?? story.score;
  const dir = score?.impacts?.[0]?.direction ?? 0;
  let label: "bullish" | "bearish" | "neutral" = "neutral";
  if (dir > 0.1) label = "bullish";
  else if (dir < -0.1) label = "bearish";
  return { text: labelText(label), color: labelColor(label) };
}

type ReturnedStory = NonNullable<ReturnType<typeof useStore.getState>["stories"][number]>;

export function StoryStream() {
  const stories = useStore((s) => s.stories);
  return (
    <div className="flex flex-col h-full">
      <div className="text-sm font-semibold mb-2">Live headline stream</div>
      <div className="flex-1 overflow-y-auto scrollbar-thin space-y-1.5 pr-1">
        {stories.length === 0 && (
          <div className="text-xs text-slate-500">Waiting for headlines…</div>
        )}
        {stories.map((s) => {
          const score = s.latest_score ?? s.score;
          const { text, color } = storySentiment(s);
          const insts = s.instruments ?? score?.impacts?.map((i) => i.instrument) ?? [];
          return (
            <div key={s.id} className="bg-slate-900 border border-slate-800 rounded p-2">
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm">{s.headline}</span>
                <span className={`text-xs font-semibold whitespace-nowrap ${color}`}>{text}</span>
              </div>
              <div className="flex items-center gap-2 mt-1 text-[11px] text-slate-500">
                <span>{toLocalTime(s.first_seen)}</span>
                <span>{(s.source ?? s.source_ids?.[0] ?? "—")}</span>
                {insts.map((i) => (
                  <span key={i} className="text-slate-400">
                    {SYMBOL_LABEL[i] ?? i}
                  </span>
                ))}
                {s.near_duplicate && <span className="text-amber-400">dup</span>}
                {s.status && <span className="text-slate-400">{s.status}</span>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
