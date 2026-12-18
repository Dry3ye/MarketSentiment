import type {
  AccuracyResponse,
  EconomicEvent,
  HealthResponse,
  PositioningResponse,
  SentimentResponse,
  Story,
} from "./types";

async function getJSON<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} -> ${res.status}`);
  return (await res.json()) as T;
}

export const api = {
  health: () => getJSON<HealthResponse>("/api/v1/health"),
  sentiment: (sym: string) => getJSON<SentimentResponse>(`/api/v1/sentiment/${sym}`),
  stories: () => getJSON<{ count: number; items: Story[] }>("/api/v1/stories"),
  events: () => getJSON<{ count: number; now: string; schedule?: EconomicEvent[]; items: EconomicEvent[] }>("/api/v1/events"),
  accuracy: () => getJSON<AccuracyResponse>("/api/v1/accuracy"),
  positioning: () => getJSON<PositioningResponse[]>("/api/v1/positioning"),
};
