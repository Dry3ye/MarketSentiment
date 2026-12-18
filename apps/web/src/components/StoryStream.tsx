import { StoryReport } from "./StoryReport";
import { useState } from "react";
import { RadioTower, Search } from "lucide-react";
import { useStore } from "../store";

export function StoryStream() {
  const stories = useStore((s) => s.stories);
  const replay = useStore((s) => s.replay);
  const [selected, select] = useState<string>();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("All");
  const rows = stories
    .map((s) => ({ s, impacts: (s.latest_score ?? s.score)?.impacts ?? [] }))
    .filter(
      ({ s, impacts }) =>
        s.headline.toLowerCase().includes(query.toLowerCase()) &&
        (filter === "All" ||
          s.id.startsWith("release-") ||
          impacts.some((i) => i.instrument === filter)),
    )
    .sort((a, b) => Date.parse(b.s.first_seen) - Date.parse(a.s.first_seen));
  return (
    <section className="panel wire">
      <div className="line toolbar">
        <h2>
          <RadioTower />
          Market wire
        </h2>
        <label>
          <Search size={15} />
          <input
            aria-label="Search headlines"
            placeholder="Search headlines"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <div className="switch">
          {["All", "NQ", "ES", "GC"].map((t) => (
            <button
              key={t}
              aria-pressed={filter === t}
              onClick={() => setFilter(t)}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      <div className="news">
        {!rows.length && (
          <div className="pad">
            {stories.length
              ? "No matching headlines."
              : "Waiting for market news…"}
          </div>
        )}
        {rows.map(({ s, impacts }) => (
          <button
            key={s.id}
            type="button"
            className="story"
            aria-haspopup="dialog"
            onClick={() => select(s.id)}
          >
            <time title={new Date(s.first_seen).toLocaleString()}>
              {new Date(s.first_seen).toLocaleTimeString("en-GB")}
            </time>
            <div>
              {s.headline} <span className="report-link">Report ↗</span>
              <small>
                {s.source_ids?.join(" · ") || s.source || "Wire"} ·{" "}
                {s.source_ids?.includes("calendar") && !replay ? (
                  s.id.startsWith("release-") ? (
                    <span>Official release · no consensus</span>
                  ) : (
                    <span className="t2">Unverified units</span>
                  )
                ) : (
                  s.status || "Received"
                )}
              </small>
            </div>
            <div className="tags">
              {impacts.length ? (
                impacts.map((i, k) => (
                  <span
                    key={k}
                    title={i.horizon}
                    className={
                      i.direction > 0 ? "up" : i.direction < 0 ? "down" : ""
                    }
                  >
                    {i.instrument}{" "}
                    {i.direction > 0 ? "↗" : i.direction < 0 ? "↘" : "–"}
                  </span>
                ))
              ) : (
                <small>
                  {s.id.startsWith("release-") ? "ES · NQ · GC" : "Unscored"}
                </small>
              )}
            </div>
          </button>
        ))}
      </div>
      {selected && (
        <StoryReport id={selected} close={() => select(undefined)} />
      )}
    </section>
  );
}
