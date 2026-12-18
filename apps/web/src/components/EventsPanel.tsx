import { useState } from "react";
import { CalendarDays, Timer, ExternalLink } from "lucide-react";
import type { EconomicEvent } from "../api/types";
import { useStore } from "../store";
import { useTime } from "./Header";
import { fmtNum } from "../utils";

function countdown(ms: number) {
  const secs = Math.max(0, Math.ceil(ms / 1000));
  const days = Math.floor(secs / 86400);
  const digits = [
    Math.floor(secs / 3600) % 24,
    Math.floor(secs / 60) % 60,
    secs % 60,
  ];
  return (
    (days ? days + "d " : "") +
    digits.map((n) => String(n).padStart(2, "0")).join(":")
  );
}
const local = (e: EconomicEvent) =>
  new Date(e.release_time).toLocaleString("en-GB", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
function Impact({ tier }: { tier?: string }) {
  return (
    <span className={"impact " + tier}>
      <i />
      {tier === "t1" ? "High" : "Medium"}
    </span>
  );
}

export function EventsPanel({
  schedule,
  clock,
  full,
}: {
  schedule: EconomicEvent[];
  clock?: string;
  full: boolean;
}) {
  const events = useStore((s) => s.events),
    replay = useStore((s) => s.replay);
  const [filter, setFilter] = useState("All");
  const time = useTime();
  const now = replay ? Date.parse(clock ?? "") : time;
  const upcoming = [...events, ...(replay ? [] : schedule)]
    .map((e) => ({ ...e, left: Date.parse(e.release_time) - now }))
    .filter(
      (e) =>
        e.actual == null && e.left > 0 && (e.tier === "t1" || e.tier === "t2"),
    )
    .sort((a, b) => a.left - b.left);
  const list = upcoming.filter(
    (e) => filter === "All" || e.tier === (filter === "High" ? "t1" : "t2"),
  );
  const next = list[0];
  return (
    <aside className="stack">
      {next && !full && (
        <a className={"quick " + next.tier} href="#radar">
          <Timer size={16} />
          <span>{next.name}</span>
          <strong>{countdown(next.left)}</strong>
        </a>
      )}
      <div className="line title">
        <h2>
          <CalendarDays />
          Event radar
        </h2>
        <div className="switch">
          {["All", "High", "Medium"].map((t) => (
            <button
              key={t}
              aria-pressed={t === filter}
              onClick={() => setFilter(t)}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      <section className="panel radar" id="radar">
        {next && (
          <div className={"hero " + next.tier}>
            <svg
              viewBox="0 0 400 200"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              {Array.from({ length: 26 }, (_, i) => (
                <path
                  key={i}
                  d={
                    "M-20 " +
                    (184 + i * 3) +
                    " C200 " +
                    (100 + i * 8) +
                    " 250 " +
                    (285 - i * 4) +
                    " 428 " +
                    (10 + i * 5)
                  }
                />
              ))}
            </svg>
            <div className="line">
              <span className="kicker">
                <Timer size={16} />
                Next release
              </span>
              <Impact tier={next.tier} />
            </div>
            <h3>{next.name}</h3>
            <strong className="timer">{countdown(next.left)}</strong>
            <small>
              {next.provider ?? "Replay"} · {local(next)} ·{" "}
              {replay
                ? "Simulation"
                : Intl.DateTimeFormat().resolvedOptions().timeZone}
            </small>
          </div>
        )}
        {!next && (
          <p className="pad">
            {clock
              ? "No upcoming releases in this selection."
              : "Loading schedule…"}
          </p>
        )}
        {list.slice(1, full ? undefined : 6).map((e) => (
          <div key={e.id} className="line release">
            <div>
              <b>{e.name}</b>
              <small>
                {local(e)} · {e.provider ?? "Replay"}
              </small>
            </div>
            <div>
              <strong>{countdown(e.left)}</strong>
              <Impact tier={e.tier} />
            </div>
          </div>
        ))}
        <div className="note">
          Impact estimated by desk ·{" "}
          {replay ? (
            "Replay clock"
          ) : (
            <>
              Selected US releases · Local time
              <br />
              Check for changes at{" "}
              <a
                href="https://www.bea.gov/news/schedule"
                target="_blank"
                rel="noreferrer"
              >
                BEA <ExternalLink size={11} />
              </a>{" "}
              or{" "}
              <a
                href="https://www.bls.gov/schedule/"
                target="_blank"
                rel="noreferrer"
              >
                BLS <ExternalLink size={11} />
              </a>
              <br />
              <a
                href="https://www.babypips.com/economic-calendar"
                target="_blank"
                rel="noreferrer"
              >
                BabyPips · Global calendar <ExternalLink size={11} />
              </a>
            </>
          )}
        </div>
      </section>
      {full && (
        <section className="panel pad">
          <h2>Reported values</h2>
          {events
            .filter((e) => e.actual != null)
            .map((e) => (
              <div key={e.id} className="line release">
                <div>
                  {e.name}
                  <small>Received {local(e)}</small>
                </div>
                <div>
                  Actual {e.actual}
                  <small>
                    Forecast {e.forecast ?? "—"} · z {fmtNum(e.surprise_z)}
                  </small>
                </div>
              </div>
            ))}
          {!events.some((e) => e.actual != null) && (
            <p>No reported values yet.</p>
          )}
        </section>
      )}
    </aside>
  );
}
