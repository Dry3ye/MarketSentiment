import { useStore } from "./store";
import type {
  EconomicEvent,
  ExpectedMoveUpdate,
  Snapshot,
  SnapshotData,
  StoryWS,
} from "./api/types";

// Subscribes to the backend WebSocket and merges pushes into the store.
// Protocol (services/api/ws.py): { channel, seq, data }.
//   snapshot        -> full state (on connect)
//   story.raw/.scored -> { id, headline, first_seen, source_ids, status, score }
//   bar             -> price bar (ignored by UI for now; polling covers prices)
//   event.update    -> economic event
//   sentiment.update-> a SentimentSnapshot for one (instrument, horizon)
//   expected-move   -> expected move for an instrument/horizon
export function connectWS(): () => void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const url = `${proto}://${location.host}/ws`;
  let ws: WebSocket;
  let stopped = false;
  let retry = 0;

  const open = () => {
    ws = new WebSocket(url);
    ws.onopen = () => {
      retry = 0;
      useStore.getState().setConnected(true);
    };
    ws.onclose = () => {
      useStore.getState().setConnected(false);
      if (!stopped) {
        retry = Math.min(retry + 1, 6);
        setTimeout(open, 500 * retry);
      }
    };
    ws.onerror = () => {
      try {
        ws.close();
      } catch {
        /* noop */
      }
    };
    ws.onmessage = (ev) => {
      let msg: { channel: string; seq: number; data: unknown };
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      const store = useStore.getState();
      const data = msg.data as Record<string, unknown>;
      switch (msg.channel) {
        case "snapshot":
          store.applySnapshotData(data as unknown as SnapshotData);
          break;
        case "story.raw":
        case "story.scored":
          store.upsertStoryWS(data as unknown as StoryWS);
          break;
        case "event.update":
          store.upsertEvent(data as unknown as EconomicEvent);
          break;
        case "sentiment.update":
          store.upsertSentiment(data as unknown as Snapshot);
          break;
        case "expected-move":
          store.upsertExpected(data as unknown as ExpectedMoveUpdate);
          break;
        default:
          break;
      }
    };
  };

  open();

  return () => {
    stopped = true;
    try {
      ws.close();
    } catch {
      /* noop */
    }
  };
}
