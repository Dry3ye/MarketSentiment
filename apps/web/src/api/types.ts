// Mirrors services/api schemas (FastAPI). Kept loose (unknown fallbacks) so the
// UI never crashes on a field the backend drops.

export type Instrument = "NQ" | "ES" | "GC" | string;
export type Horizon = "intraday" | "session" | "multi_day" | string;
export type SentimentLabel =
  | "mixed" | "no_material_news"
  | "strong_bullish"
  | "bullish"
  | "neutral"
  | "bearish"
  | "strong_bearish"
  | "not_yet";

export interface Contributor {
  story_id: string;
  headline: string;
  direction: number;
  magnitude: string;
  confidence: number;
  signed_share: number;
  reasoning?: string;
  invalidated_if?: string;
}

export interface Snapshot {
  instrument: Instrument;
  horizon: Horizon;
  score: number;
  conviction: number;
  label: SentimentLabel;
  agreement: number;
  top_contributors: Contributor[];
  price_check?: "confirm" | "contrary" | "neutral" | string;
  uncalibrated?: boolean;
}

export interface SentimentResponse {
  expected_moves?: ExpectedMoveUpdate[];
  instrument: Instrument;
  price?: number;
  price_ts?: string;
  regime?: string;
  expected_move?: {
    annualized_vol_pct?: number;
    expected_abs_move_pct?: number;
    expected_abs_move_points?: number;
    [k: string]: unknown;
  };
  snapshots: Snapshot[];
  fresh?: boolean;
}

export interface StoryScore {
  category?: string;
  summary?: string;
  status?: string;
  confidence?: number;
  impacts?: Array<{
    instrument: Instrument;
    direction: number;
    magnitude: string;
    confidence: number;
    horizon: Horizon;
  }>;
}

export interface Story {
  id: string;
  cluster_id?: string;
  headline: string;
  url?: string;
  source?: string;
  source_ids?: string[];
  first_seen: string;
  status?: string;
  relevant?: boolean;
  unscored?: boolean;
  score?: StoryScore | null;
  latest_score?: StoryScore | null;
  sentiment_label?: SentimentLabel;
  sentiment_score?: number;
  instruments?: Instrument[];
  near_duplicate?: boolean;
  cluster_size?: number;
}

export interface EconomicEvent {
  id: string;
  tier?: string;
  provider?: string;
  release_time: string;
  name: string;
  country?: string;
  category?: string;
  scheduled_at?: string;
  forecast?: number | null;
  actual?: number | null;
  surprise_z?: number | null;
  typical_surprise?: number | null;
  scoreable?: boolean;
}

export interface SourceState {
  enabled?: boolean;
  health?: {last_ok_at?: string};
  id: string;
  type: string;
  weight?: number;
  fresh?: boolean;
  mocked?: boolean;
  status?: string;
  note?: string;
}

export interface HealthResponse {
  scoring?: { configured: boolean; reports?: boolean; eligible: string[] };
  run_mode: "replay" | "live";
  replay: boolean;
  sources: SourceState[];
  price_fresh?: boolean;
  news_fresh?: boolean;
  generated_at: string;
}

export interface AccuracyResponse {
  sample_size: number;
  hit_rate?: number | null;
  avg_abs_return?: number | null;
  by_score_bucket?: Record<string, unknown>;
  note?: string;
  [k: string]: unknown;
}

export interface PositioningResponse {
  instrument: Instrument;
  net_contracts: number;
  lean: "long" | "short" | "flat" | string;
  net_pct?: number | null;
  as_of?: string;
  source?: string;
  note?: string;
}

// ---- WebSocket protocol (services/api/ws.py: {channel, seq, data}) ----------
// Channels: snapshot (full state on connect) | story.raw | story.scored |
// bar | event.update | sentiment.update | expected-move

export interface BarUpdate {
  symbol: string;
  ts: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

export interface ExpectedMoveUpdate {
  instrument: Instrument;
  horizon?: Horizon;
  price?: number;
  expected_abs_move_pct?: number;
  expected_abs_move_points?: number;
  annualized_vol_pct?: number;
  [k: string]: unknown;
}

// A story as pushed over the wire (lighter than the REST Story).
export interface StoryWS {
  id: string;
  headline: string;
  first_seen: string;
  source_ids?: string[];
  status?: string;
  scoring?: string;
  model?: string;
  relevant?: boolean;
  unscored?: boolean;
  score?: StoryScore | null;
}

export interface SnapshotData {
  replay: boolean;
  regime?: string;
  sources: SourceState[];
  stories: StoryWS[];
  events: EconomicEvent[];
  snapshots: Snapshot[];
  expected: ExpectedMoveUpdate[];
}

export interface WSMessage {
  channel: string;
  seq: number;
  data: unknown;
}

