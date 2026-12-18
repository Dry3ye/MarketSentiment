import { useEffect, useState } from "react";
import { useStore } from "./store";
import { connectWS } from "./ws";
import { api } from "./api/client";
import { Header } from "./components/Header";
import { ReplayBanner } from "./components/ReplayBanner";
import { FeedStatus } from "./components/FeedStatus";
import { InstrumentCard } from "./components/InstrumentCard";
import { StoryStream } from "./components/StoryStream";
import { EventsPanel } from "./components/EventsPanel";
import { AccuracyPanel } from "./components/AccuracyPanel";
import { PositioningPanel } from "./components/PositioningPanel";

const SYMBOLS = ["NQ", "ES", "GC"];

export default function App() {
  const [tab, setTab] = useState("Desk");
  const [horizon, setHorizon] = useState("session");
  const [calendar, setCalendar] =
    useState<Awaited<ReturnType<typeof api.events>>>();
  const setREST = useStore((s) => s.setREST);
  const upsertStoryWS = useStore((s) => s.upsertStoryWS);
  const upsertEvent = useStore((s) => s.upsertEvent);

  // Live WebSocket feed (primary).
  useEffect(() => connectWS(), []);

  // Polling fallback / backfill so the UI is correct even if WS drops.
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const [health, stories, events] = await Promise.all([
          api.health(),
          api.stories(),
          api.events(),
        ]);
        if (!alive) return;
        const instruments: Record<
          string,
          ReturnType<typeof useStore.getState>["instruments"][string]
        > = {};
        await Promise.all(
          SYMBOLS.map(async (sym) => {
            const s = await api.sentiment(sym);
            if (!alive) return;
            instruments[sym] = {
              snapshots: s.snapshots,
              price: s.price,
              price_ts: s.price_ts,
              regime: s.regime,
              expected_move: s.expected_moves?.[0],
              fresh: s.fresh,
            };
          }),
        );
        if (!alive) return;
        setREST(health, instruments);
        setCalendar(events);
        stories.items.forEach((s) =>
          upsertStoryWS({
            id: s.id,
            headline: s.headline,
            first_seen: s.first_seen,
            source_ids: s.source_ids,
            status: s.status,
            relevant: s.relevant,
            score: s.latest_score ?? s.score,
          }),
        );
        events.items.forEach((e) => upsertEvent(e));
        // positioning + accuracy change slowly; refresh them each tick
        try {
          const [pos, acc] = await Promise.all([
            api.positioning(),
            api.accuracy(),
          ]);
          if (!alive) return;
          useStore.getState().setPositioning(pos);
          useStore.getState().setAccuracy(acc);
        } catch {
          /* backend endpoints not ready */
        }
      } catch {
        /* backend not ready yet */
      }
    };
    tick();
    const id = setInterval(tick, 4000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [setREST, upsertStoryWS, upsertEvent]);

  return (
    <>
      <ReplayBanner />
      <Header tab={tab} select={setTab} />
      <main className={tab === "Desk" ? "desk" : "single"}>
        {(tab === "Desk" || tab === "Research") && (
          <div className="stack">
            {tab === "Desk" && (
              <>
                <div className="line title">
                  <h1>Market sentiment</h1>
                  <div className="switch">
                    {["intraday", "session", "multi_day"].map((h) => (
                      <button
                        key={h}
                        aria-pressed={h === horizon}
                        onClick={() => setHorizon(h)}
                      >
                        {h.replace("_", "-")}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="cards">
                  {SYMBOLS.map((s) => (
                    <InstrumentCard key={s} symbol={s} horizon={horizon} />
                  ))}
                </div>
              </>
            )}
            <StoryStream />
            {tab === "Research" && (
              <>
                <PositioningPanel />
                <section className="panel pad">
                  <h2>Signal accuracy</h2>
                  <AccuracyPanel />
                </section>
              </>
            )}
          </div>
        )}
        {(tab === "Desk" || tab === "Calendar") && (
          <EventsPanel
            schedule={calendar?.schedule ?? []}
            clock={calendar?.now}
            full={tab === "Calendar"}
          />
        )}
        {tab === "Feeds" && <FeedStatus />}
      </main>
      <footer>
        Decision support only · Scores are uncalibrated. Releases without consensus
        are informational. Verify releases independently.
      </footer>
    </>
  );
}
