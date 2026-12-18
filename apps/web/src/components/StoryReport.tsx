import { useEffect, useRef, useState } from "react";
import { ExternalLink, FileText, X } from "lucide-react";

const instruments = { ES: "S&P 500", NQ: "Nasdaq 100", GC: "Gold" };
type Symbol = keyof typeof instruments;
interface Market {
  price: number | null;
  quote_time: string | null;
  delayed: boolean;
  move_1h: number | null;
  move_15m: number | null;
  since_wire: number | null;
  net_contracts: number | null;
  position_date: string | null;
  direction: number | null;
  confidence: number | null;
}
interface Item {
  author: string;
  text: string;
  url: string;
  date: string;
}
interface Report {
  context?: {
    articles?: Item[];
    posts?: Item[];
    news_error?: boolean;
    posts_error?: boolean;
    x_search?: string;
  };
  release?: {
    series: string;
    period: string;
    actual: number;
    previous: number | null;
    unit: string;
    source: string;
    date?: string;
  };
  headline: string;
  sources: string[];
  first_seen: string;
  as_of: string;
  source_url?: string;
  excerpt?: string;
  replay: boolean;
  unverified: boolean;
  topics: string[];
  markets: Record<Symbol, Market>;
  generated?: string;
  model?: string;
  analysis?: Record<
    Symbol | "overview" | "watch" | "implications" | "gaps",
    string
  > & { facts: string[] };
  coverage?: string;
  retrieval_note?: string;
  article_words?: number;
  article_text?: string;
  error?: string;
}
const date = (s: string) =>
  new Date(s).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
const pct = (v: number | null) =>
  v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(2) + "%";
const number = (v: number | null, digits = 0) =>
  v == null
    ? "—"
    : v.toLocaleString("en-US", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });

function Coverage({ report }: { report: Report }) {
  const ctx = report.context;
  if (!ctx || report.replay) return null;
  return (
    <div className="coverage">
      {(["articles", "posts"] as const).map((kind) => {
        const posts = kind === "posts";
        const rows = ctx[kind] ?? [];
        const unavailable = posts ? ctx.posts_error : ctx.news_error;
        return (
          <section key={kind}>
            <div className="line">
              <h3>{posts ? "Community reactions" : "Related coverage"}</h3>
              <small>
                {rows.length} {posts ? "posts" : "articles"}
              </small>
            </div>
            <small>
              {posts
                ? "Bluesky · Public opinions, unverified"
                : "Publisher headlines via Google News"}
            </small>
            {!rows.length && (
              <p>
                {unavailable
                  ? "Source temporarily unavailable."
                  : "No close matches for this event."}
              </p>
            )}
            {rows.map((item, i) => (
              <a
                key={item.url}
                href={item.url}
                target="_blank"
                rel="noreferrer"
              >
                <span className="line">
                  <b>
                    [{posts ? "P" : "A"}
                    {i + 1}] {item.author}
                  </b>
                  <ExternalLink size={13} />
                </span>
                <span>{item.text}</span>
                <small>{date(item.date)}</small>
              </a>
            ))}
            {posts && ctx.x_search && (
              <a
                className="search-x"
                href={ctx.x_search}
                target="_blank"
                rel="noreferrer"
              >
                Search this event on X ↗
              </a>
            )}
          </section>
        );
      })}
    </div>
  );
}

function ReleaseSummary({
  release: r,
}: {
  release: NonNullable<Report["release"]>;
}) {
  const period = /^\d{4}-\d{2}$/.test(r.period)
    ? new Date(r.period + "-01T00:00:00Z").toLocaleString("en-GB", {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      })
    : r.period;
  const movement =
    r.actual === 0
      ? "were unchanged"
      : (r.actual > 0 ? "rose" : "fell") +
        " " +
        Math.abs(r.actual).toFixed(2) +
        "%";
  const label: Record<string, string> = {
    cpi:
      "Seasonally adjusted US consumer prices " +
      movement +
      " month over month",
    pce: "US personal consumption prices " + movement + " year over year",
    gdp:
      "Real US GDP " +
      (r.actual >= 0 ? "grew" : "contracted") +
      " at a " +
      Math.abs(r.actual) +
      "% annualised pace",
    nfp:
      "US nonfarm payrolls changed by " +
      (r.actual * 1000).toLocaleString() +
      " jobs",
    ahe: "Average hourly earnings " + movement + " year over year",
    unemployment: "US unemployment stood at " + r.actual + "%",
  };
  return (
    <p>
      {period} · {label[r.series] ?? r.actual + r.unit}.{" "}
      {r.previous != null
        ? "The previous reading was " + r.previous + r.unit + ". "
        : ""}
      Without consensus, the engine cannot measure a surprise.
    </p>
  );
}

function LocalRead({ symbol, report }: { symbol: Symbol; report: Report }) {
  const m = report.markets[symbol];
  const event = report.release?.series;
  const inflation = event === "cpi" || event === "pce";
  const labour = event === "nfp" || event === "ahe" || event === "unemployment";
  const rates = inflation || labour || report.topics.includes("central bank");
  const oil = report.topics.includes("oil supply");
  const text = {
    ES: oil
      ? "Compare energy producers with transport and consumer shares. Higher fuel costs can pull their margins in opposite directions."
      : rates
        ? "Check Treasury yields and how many S&P sectors participate. Lower yields can help valuations, but weaker demand may offset that effect."
        : "Check sector breadth. A move concentrated in one company may have limited impact on the broader S&P 500.",
    NQ: oil
      ? "An oil shock can raise inflation expectations. Watch whether longer yields rise and technology shares lag the S&P."
      : rates
        ? "Compare Nasdaq with the S&P as yields adjust. Higher real yields reduce the present value of future earnings, especially for growth companies."
        : "Check whether large technology stocks and semiconductors confirm the headline’s effect on the Nasdaq 100.",
    GC: oil
      ? "Compare demand for safety with moves in the dollar and real yields. A stronger dollar may offset demand for gold."
      : rates
        ? "Watch real yields and the dollar together. Falling real yields reduce the cost of holding gold, while a stronger dollar can offset that support."
        : "Look for a move in the dollar, real yields or demand for safety before attributing a gold move to this story.",
  };
  return (
    <p>
      <small>Market context · rules</small>
      {text[symbol]}
      {m.move_15m != null && <span> Latest 15 min: {pct(m.move_15m)}.</span>}
    </p>
  );
}
function MarketSection({ symbol, report }: { symbol: Symbol; report: Report }) {
  const m = report.markets[symbol];
  const bias =
    m.direction == null
      ? "Unavailable"
      : m.direction > 0
        ? "Bullish"
        : m.direction < 0
          ? "Bearish"
          : "Neutral";
  return (
    <section className="report-market">
      <div className="line">
        <h3>
          {symbol} · {instruments[symbol]}
        </h3>
        <strong>{number(m.price, 2)}</strong>
      </div>
      <small>
        {m.quote_time
          ? (m.delayed ? "Delayed quote · " : "Quote · ") + date(m.quote_time)
          : "Quote unavailable"}
      </small>
      <dl>
        <dt>15 min</dt>
        <dd>{pct(m.move_15m)}</dd>
        <dt>1 hour</dt>
        <dd>{pct(m.move_1h)}</dd>
        <dt>Since wire</dt>
        <dd>{pct(m.since_wire)}</dd>
        <dt>Local bias</dt>
        <dd>{bias}</dd>
        <dt>Rule confidence</dt>
        <dd>{pct(m.confidence == null ? null : m.confidence * 100)}</dd>
        <dt>Net contracts</dt>
        <dd>{number(m.net_contracts)}</dd>
      </dl>
      <small>
        CFTC · {symbol === "GC" ? "Managed money" : "Leveraged funds"}{" "}
        {m.position_date?.slice(0, 10)}
      </small>
      {report.analysis ? (
        <p>{report.analysis[symbol]}</p>
      ) : (
        <LocalRead report={report} symbol={symbol} />
      )}
    </section>
  );
}

export function StoryReport({ id, close }: { id: string; close: () => void }) {
  const modal = useRef<HTMLDialogElement>(null);
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const dialog = modal.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const path = "/api/v1/stories/" + encodeURIComponent(id) + "/report";
    async function load() {
      setError("");
      setLoading(true);
      try {
        for (const method of ["GET", "preview", "POST"]) {
          const res = await fetch(
            method === "preview" ? path + "?preview=true" : path,
            {
              method: method === "preview" ? "GET" : method,
              signal: controller.signal,
              headers: {
                "X-MarketSentiment": "report",
                "Content-Type": "application/json",
              },
            },
          );
          if (!res.ok)
            throw new Error(
              res.status === 404
                ? "Story expired. Refresh the wire."
                : "AI request unavailable. Showing the evidence retrieved so far.",
            );
          const data: Report = await res.json();
          if (controller.signal.aborted) return;
          setReport(data);
          setError(data.error ?? "");
        }
      } catch (e) {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Report unavailable");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    load();
    return () => controller.abort();
  }, [id]);
  return (
    <dialog
      ref={modal}
      className="brief"
      aria-label="Market impact report"
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div>
        <div className="line briefbar">
          <h2>
            <FileText />
            MarketSentiment · Impact report
          </h2>
          <button aria-label="Close report" onClick={close}>
            <X />
          </button>
        </div>
        <div className="briefbody">
          {report && (
            <>
              <small>
                {report.replay ? "REPLAY · " : ""}
                {report.sources.join(" · ").toUpperCase()} ·{" "}
                {report.release
                  ? "Received " + date(report.first_seen)
                  : date(report.first_seen)}
              </small>
              <h2>{report.headline}</h2>
              {report.release && (
                <div className="print-row">
                  <div>
                    <small>
                      {report.release.source.toUpperCase()} ·{" "}
                      {report.release.period}
                    </small>
                    <strong>
                      {report.release.actual}
                      {report.release.unit}
                    </strong>
                  </div>
                  <div>
                    <small>Previous</small>
                    <strong>
                      {report.release.previous == null
                        ? "—"
                        : report.release.previous + report.release.unit}
                    </strong>
                  </div>
                  <div>
                    <small>Published</small>
                    <strong>{report.release.date ?? "Not verified"}</strong>
                  </div>
                </div>
              )}
              {report.release && <ReleaseSummary release={report.release} />}
              {report.unverified && (
                <p className="t2">
                  Unverified macro units. The displayed surprise and directional
                  score are excluded from this analysis.
                </p>
              )}
              {report.excerpt && report.excerpt !== report.headline && (
                <details className="source-text">
                  <summary>Feed excerpt</summary>
                  <p>{report.excerpt}</p>
                </details>
              )}
              {report.source_url && /^https?:\/\//i.test(report.source_url) && (
                <a href={report.source_url} target="_blank" rel="noreferrer">
                  Original source <ExternalLink size={13} />
                </a>
              )}
              {report.article_text && (
                <details className="source-text">
                  <summary>
                    Publisher text · {report.article_words} words
                  </summary>
                  <p>{report.article_text}</p>
                </details>
              )}
              {report.retrieval_note && (
                <small>
                  {report.retrieval_note} · {report.coverage}
                </small>
              )}
            </>
          )}
          <div aria-live="polite" className="briefstatus">
            {loading && (
              <span>
                {report?.context
                  ? "Analysing the evidence for ES, NQ and gold…"
                  : "Finding event coverage and public discussion…"}
              </span>
            )}
            {error && <span>{error}</span>}
            {report?.analysis && !loading && (
              <>
                <b>What happened</b>
                <p>{report.analysis.overview}</p>
                <small>
                  {report.model} · {report.generated && date(report.generated)}{" "}
                  · AI analysis
                </small>
              </>
            )}
          </div>
          {report?.analysis && !loading && (
            <>
              {!!report.analysis.facts?.length && (
                <section className="fact-list">
                  <h3>Key facts and figures</h3>
                  <ul>
                    {report.analysis.facts.map((fact, i) => (
                      <li key={i}>{fact}</li>
                    ))}
                  </ul>
                </section>
              )}
              {report.analysis.implications && (
                <>
                  <h3>Why it matters</h3>
                  <p>{report.analysis.implications}</p>
                </>
              )}
            </>
          )}
          {report && (
            <>
              <Coverage report={report} />
              <h3>Impact by market</h3>
              <div className="report-grid">
                {(Object.keys(instruments) as Symbol[]).map((s) => (
                  <MarketSection key={s} symbol={s} report={report} />
                ))}
              </div>
              {report.analysis && (
                <>
                  <h3>What to watch</h3>
                  <p>{report.analysis.watch}</p>
                  {report.analysis.gaps && (
                    <>
                      <h3>What remains uncertain</h3>
                      <p>{report.analysis.gaps}</p>
                    </>
                  )}
                </>
              )}
              <small>
                Snapshot · {date(report.as_of)} · Local time. Changes use
                available futures bars and do not establish causation. A dash
                means insufficient data. Rule confidence is uncalibrated. AI
                scenarios may be wrong.
              </small>
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}
