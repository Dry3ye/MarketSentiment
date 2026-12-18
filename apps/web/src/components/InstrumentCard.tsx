import { Cpu, Landmark, Layers, ChevronDown } from "lucide-react";
import { useStore } from "../store";
import { labelText, fmtNum } from "../utils";

const specs = {
  NQ: ["Nasdaq 100", Cpu, "#a598ff"],
  ES: ["S&P 500", Landmark, "#66b6ff"],
  GC: ["Gold", Layers, "#ffce77"],
} as const;

function Dial({ score }: { score?: number }) {
  const angle = (score ?? 0) * 0.9;
  return (
    <div className="dial">
      <svg viewBox="0 0 240 128" aria-hidden="true">
        {Array.from({ length: 61 }, (_, i) => {
          const color = i < 25 ? "#ff647c" : i > 35 ? "#38e6b4" : "#96a8c2";
          return (
            <g key={i} transform={"rotate(" + (i * 3 - 90) + " 120 118)"}>
              <path
                d="M120 12v13"
                stroke={color}
                strokeWidth="3.1"
                opacity={score == null ? 0.19 : 0.88}
              />
              {i % 5 === 0 && (
                <path d="M120 29v5" stroke="#526374" strokeWidth="1.5" />
              )}
            </g>
          );
        })}
        {score != null && (
          <g transform={"rotate(" + angle + " 120 118)"}>
            <circle
              cx="120"
              cy="18"
              r="8"
              fill="#101721"
              stroke="white"
              strokeWidth="3"
            />
            <path d="M116 32h8l-4 6z" fill="white" />
          </g>
        )}
      </svg>
      <div className="reading">
        {score == null ? "—" : (score > 0 ? "+" : "") + fmtNum(score, 0)}
        <small>Sentiment</small>
      </div>
      <span>−100</span>
      <span>+100</span>
    </div>
  );
}

export function InstrumentCard({
  symbol,
  horizon,
}: {
  symbol: string;
  horizon: string;
}) {
  const inst = useStore((s) => s.instruments[symbol]);
  const snap = inst?.snapshots.find((s) => s.horizon === horizon);
  const [name, Icon, color] = specs[symbol as keyof typeof specs];
  const score = snap?.label === "no_material_news" ? undefined : snap?.score;
  const conviction = Math.round((snap?.conviction ?? 0) * 100);
  const move = inst?.expected_move;
  return (
    <article className="panel instrument">
      <div className="line">
        <div className="asset">
          <i style={{ color, background: color + "18" }}>
            <Icon size={20} />
          </i>
          <div>
            <b>{symbol}</b>
            <small>{name}</small>
          </div>
        </div>
        <div className="quote">
          {inst?.price != null
            ? inst.price.toLocaleString("en-US", { minimumFractionDigits: 2 })
            : "No quote"}
          {inst?.price_ts && (
            <small title={new Date(inst.price_ts).toLocaleString()}>
              {inst.fresh === false ? "Delayed · " : "As of "}
              {new Date(inst.price_ts).toLocaleString("en-GB", {
                day: "numeric",
                month: "short",
                hour: "2-digit",
                minute: "2-digit",
              })}
            </small>
          )}
        </div>
      </div>
      <Dial score={score} />
      <div
        className={
          "bias " +
          (snap?.label.includes("bull")
            ? "up"
            : snap?.label.includes("bear")
              ? "down"
              : "")
        }
      >
        {snap ? labelText(snap.label) : "Awaiting signal"}
      </div>
      <div className="line confidence">
        Conviction <strong>{score == null ? "—" : conviction + "%"}</strong>
      </div>
      <div className="track">
        <div style={{ width: conviction + "%" }} />
      </div>
      <details>
        <summary>
          Signal drivers <ChevronDown size={14} />
        </summary>
        {snap?.top_contributors?.map((c) => (
          <p key={c.story_id}>
            {c.headline}
            <small>{c.reasoning}</small>
          </p>
        ))}
        {!snap?.top_contributors?.length && <p>No contributors yet.</p>}
        {move && (
          <p>
            Expected move ({move.horizon}) ±
            {fmtNum(move.expected_abs_move_pct, 2)}% ·{" "}
            {fmtNum(move.expected_abs_move_points, 1)} pts
          </p>
        )}
      </details>
    </article>
  );
}
