import {
  Activity,
  CalendarDays,
  Database,
  LayoutGrid,
  Newspaper,
  Radio,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useStore } from "../store";

export function useTime() {
  const [time, setTime] = useState(Date.now);
  useEffect(() => {
    const id = setInterval(() => setTime(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  return time;
}
const cities = [
  ["New York", "America/New_York"],
  ["London", "Europe/London"],
  ["Local", undefined],
] as const;
const tabs = [
  ["Desk", LayoutGrid],
  ["Calendar", CalendarDays],
  ["Research", Newspaper],
  ["Feeds", Database],
] as const;

export function Header({
  tab,
  select,
}: {
  tab: string;
  select: (t: string) => void;
}) {
  const time = useTime();
  const replay = useStore((s) => s.replay),
    connected = useStore((s) => s.connected);
  return (
    <header>
      <div className="shell">
        <div className="brand">
          <Activity size={30} strokeWidth={3} />
          MarketSentiment
        </div>
        <nav>
          {tabs.map(([name, Icon]) => (
            <button
              key={name}
              aria-pressed={tab === name}
              onClick={() => select(name)}
            >
              <Icon size={16} />
              {name}
            </button>
          ))}
        </nav>
        <div className="clocks">
          {cities.map(([city, timeZone]) => (
            <div
              key={city}
              title={
                timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone
              }
            >
              {city}
              <strong>
                {new Date(time).toLocaleTimeString("en-GB", { timeZone })}
              </strong>
            </div>
          ))}
        </div>
        <span className={connected ? "online" : "offline"}>
          <Radio size={15} />
          {connected ? (replay ? "Replay" : "Live") : "Offline"}
        </span>
      </div>
    </header>
  );
}
