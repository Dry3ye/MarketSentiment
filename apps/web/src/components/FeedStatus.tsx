import { Database } from "lucide-react";
import { useStore } from "../store";

export function FeedStatus() {
  const sources = useStore((s) => s.sources);
  const scoring = useStore((s) => s.scoring);
  return (
    <section className="panel pad">
      <h2>
        <Database />
        Feed health
      </h2>
      {!sources.length && <p>Waiting for source status…</p>}
      <div className="line release">
        <div>
          <b>BabyPips</b> · calendar
          <small>Opens separately · no automated data collection</small>
        </div>
        <a
          href="https://www.babypips.com/economic-calendar"
          target="_blank"
          rel="noreferrer"
        >
          Open calendar ↗
        </a>
      </div>
      {scoring && (
        <div className="line release">
          <div>
            <b>OpenRouter</b> · Wire reports
            <small>
              {scoring.eligible.length
                ? "AI-eligible sources: " + scoring.eligible.join(", ")
                : "Opened reports send available article text and market statistics to OpenRouter. Background scoring uses local rules."}
            </small>
          </div>
          <span>
            {scoring.reports
              ? "On demand"
              : scoring.configured
                ? scoring.eligible.length
                  ? "Configured"
                  : "Idle"
                : "Disabled"}
          </span>
        </div>
      )}
      {sources.map((s) => {
        const last = s.health?.last_ok_at;
        const state =
          s.mocked || s.enabled === false
            ? "Disabled"
            : !s.fresh
              ? "Unavailable"
              : !last
                ? "Pending"
                : "Connected";
        return (
          <div className="line release" key={s.id}>
            <div>
              <b>{s.id.toUpperCase()}</b> · {s.type}
              <small>{s.note}</small>
            </div>
            <div
              className={
                state === "Connected"
                  ? "up"
                  : state === "Unavailable"
                    ? "down"
                    : ""
              }
            >
              {state}
              <small>{last && new Date(last).toLocaleString()}</small>
            </div>
          </div>
        );
      })}
    </section>
  );
}
