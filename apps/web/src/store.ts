import { create } from "zustand";
import type {
  AccuracyResponse,
  EconomicEvent,
  ExpectedMoveUpdate,
  HealthResponse,
  PositioningResponse,
  Snapshot,
  SnapshotData,
  SourceState,
  Story,
  StoryWS,
} from "./api/types";

export interface InstrumentState {
  snapshots: Snapshot[];
  expected_move?: ExpectedMoveUpdate;
  price?: number;
  price_ts?: string;
  regime?: string;
  fresh?: boolean;
}

interface AppState {
  scoring?: HealthResponse["scoring"];
  connected: boolean;
  replay: boolean;
  regime?: string;
  sources: SourceState[];
  instruments: Record<string, InstrumentState>;
  stories: Story[];
  events: EconomicEvent[];
  positioning: PositioningResponse[];
  accuracy: AccuracyResponse | null;
  setConnected: (c: boolean) => void;
  applySnapshotData: (s: SnapshotData) => void;
  upsertStoryWS: (s: StoryWS) => void;
  upsertEvent: (e: EconomicEvent) => void;
  upsertSentiment: (s: Snapshot) => void;
  upsertExpected: (e: ExpectedMoveUpdate) => void;
  setREST: (health: HealthResponse, instruments: Record<string, InstrumentState>) => void;
  setPositioning: (p: PositioningResponse[]) => void;
  setAccuracy: (a: AccuracyResponse | null) => void;
}

const emptyInst = (): InstrumentState => ({ snapshots: [] });

function normStoryWS(s: StoryWS): Story {
  return {
    id: s.id,
    headline: s.headline,
    first_seen: s.first_seen,
    source_ids: s.source_ids,
    status: s.status,
    latest_score: s.score,
    score: s.score,
    relevant: s.relevant,
    unscored: s.unscored,
  };
}

export const useStore = create<AppState>((set) => ({
  connected: false,
  replay: false,
  regime: undefined,
  sources: [],
  instruments: { NQ: emptyInst(), ES: emptyInst(), GC: emptyInst() },
  stories: [],
  events: [],
  positioning: [],
  accuracy: null,
  setConnected: (connected) => set({ connected }),
  applySnapshotData: (sd) =>
    set((state) => {
      const instruments: Record<string, InstrumentState> = { ...state.instruments };
      for (const snap of sd.snapshots) {
        const inst = instruments[snap.instrument] || emptyInst();
        const others = inst.snapshots.filter((x) => x.horizon !== snap.horizon);
        instruments[snap.instrument] = { ...inst, snapshots: [...others, snap] };
      }
      for (const em of sd.expected) {
        if (!em.instrument) continue;
        const inst = instruments[em.instrument] || emptyInst();
        instruments[em.instrument] = { ...inst, expected_move: em };
      }
      const stories = [...sd.stories.map(normStoryWS)].slice(0, 200);
      return {
        replay: sd.replay,
        regime: sd.regime,
        sources: sd.sources,
        instruments,
        stories,
        events: [...sd.events],
      };
    }),
  upsertStoryWS: (s) =>
    set((state) => {
      const ns = normStoryWS(s);
      const without = state.stories.filter((x) => x.id !== ns.id);
      return { stories: [ns, ...without].slice(0, 200) };
    }),
  upsertEvent: (e) =>
    set((state) => {
      const without = state.events.filter((x) => x.id !== e.id);
      return { events: [e, ...without] };
    }),
  upsertSentiment: (snap) =>
    set((state) => {
      const inst = state.instruments[snap.instrument] || emptyInst();
      const others = inst.snapshots.filter((x) => x.horizon !== snap.horizon);
      return {
        instruments: {
          ...state.instruments,
          [snap.instrument]: { ...inst, snapshots: [...others, snap] },
        },
      };
    }),
  upsertExpected: (em) =>
    set((state) => {
      if (!em.instrument) return {};
      const inst = state.instruments[em.instrument] || emptyInst();
      return {
        instruments: { ...state.instruments, [em.instrument]: { ...inst, expected_move: em } },
      };
    }),
  setREST: (health, instruments) =>
    set((state) => ({
      replay: health.replay,
      scoring: health.scoring,
      sources: health.sources,
      instruments: { ...state.instruments, ...instruments },
    })),
  setPositioning: (positioning) => set({ positioning }),
  setAccuracy: (accuracy) => set({ accuracy }),
}));
