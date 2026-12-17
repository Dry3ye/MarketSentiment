import { useEffect } from "react";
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
        const instruments: Record<string, ReturnType<typeof useStore.getState>["instruments"][string]> = {};
        await Promise.all(
          SYMBOLS.map(async (sym) => {
            const s = await api.sentiment(sym);
            if (!alive) return;
            instruments[sym] = {
              snapshots: s.snapshots,
              price: s.price,
              regime: s.regime,
              expected_move: s.expected_move as never,
              fresh: s.fresh,
            };
          })
        );
        if (!alive) return;
        setREST(health, instruments);
        stories.items.forEach((s) =>
          upsertStoryWS({
            id: s.id,
            headline: s.headline,
            first_seen: s.first_seen,
            source_ids: s.source_ids,
            status: s.status,
            relevant: s.relevant,
            score: s.latest_score ?? s.score,
          })
        );
        events.items.forEach((e) => upsertEvent(e));
        // positioning + accuracy change slowly; refresh them each tick
        try {
          const [pos, acc] = await Promise.all([api.positioning(), api.accuracy()]);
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
    <div className="min-h-screen flex flex-col">
      <ReplayBanner />
      <Header />
      <main className="flex-1 grid grid-cols-1 lg:grid-cols-3 gap-4 p-4">
        <section className="lg:col-span-2 space-y-4">
          <FeedStatus />
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {SYMBOLS.map((s) => (
              <InstrumentCard key={s} symbol={s} />
            ))}
          </div>
          <PositioningPanel />
          <div className="bg-slate-900 border border-slate-800 rounded-lg p-3">
            <EventsPanel />
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-lg p-3">
            <div className="text-sm font-semibold mb-2">Accuracy & honesty</div>
            <AccuracyPanel />
          </div>
        </section>
        <section className="lg:col-span-1 bg-slate-900 border border-slate-800 rounded-lg p-3 h-[70vh]">
          <StoryStream />
        </section>
      </main>
      <footer className="border-t border-slate-800 px-4 py-2 text-[11px] text-slate-500">
        Decision support only — Bullish / Bearish / Neutral / Mixed with a confidence level. Not investment advice;
        no buy/sell instructions. Verify with your own sources before acting.
      </footer>
    </div>
  );
}
