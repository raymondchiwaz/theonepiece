import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { StyleSpecification } from "maplibre-gl";
import { Map as Chart, MapGeoJSON, useMapInstance } from "./components/ui/map";
import { drawPoster } from "./poster";
import newsCoo from "./assets/news-coo.png";
import {
  CATEGORIES, LEVELS, SEA, STAKES, STATES,
  berries, countdown, formatDate, shortBerries,
  type Article, type Bounty, type Countries, type CountryProperties, type Crew, type Fight, type Side,
} from "./data";

const CHART_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "sea", type: "background", paint: { "background-color": "#a9bfb5" } }],
};

const WORLD: [[number, number], [number, number]] = [[-168, -56], [180, 78]];

const TITLES = [["Cabin Boy", "฿0"], ["Rookie", "฿10M"], ["Notorious", "฿50M"], ["Supernova", "฿100M"], ["Warlord-class", "฿500M"], ["Emperor-class", "฿1B"]];

// ------------------------------------------------------------------ chrome

export function Masthead({ issue, guildId, hasDefault, onSwitch }: { issue: number; guildId: string; hasDefault: boolean; onSwitch: (id: string) => void }) {
  const [draft, setDraft] = useState(guildId);
  useEffect(() => setDraft(guildId), [guildId]);
  const edition = (
    <form className="edition-form" onSubmit={(event) => { event.preventDefault(); onSwitch(draft); }}>
      <label>Discord server ID<input value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="1053658994675302491" inputMode="numeric" /></label>
      <button type="submit">Read edition</button>
    </form>
  );
  return (
    <header className="masthead">
      <div className="folio">
        <span>Vol. I · No. {Math.max(issue, 1)}</span>
        <span className="folio-date">{formatDate(new Date().toISOString(), "long")}</span>
        <span>Price ฿1,000 · Delivered by News Coo</span>
      </div>
      <div className="nameplate">
        <NewsCoo />
        <div>
          <p className="ears">The World Economic Journal</p>
          <h1>Morgans World News</h1>
          <p className="motto">“Truth, spectacle, and the state of the Grand Line”</p>
        </div>
        <NewsCoo flipped />
      </div>
      <nav className="section-nav" aria-label="Sections">
        <a href="#a1"><b>A1</b> Front Page</a>
        <a href="#b1"><b>B1</b> Sports</a>
        <a href="#c1"><b>C1</b> Markets</a>
        <a href="#d1"><b>D1</b> Wanted</a>
        <a href="#e1"><b>E1</b> Classifieds</a>
      </nav>
      {guildId && hasDefault ? <details className="edition-switch"><summary>Reading this server's edition · switch</summary>{edition}</details> : !guildId && <div className="edition-switch open">{edition}</div>}
      <p className="disclaimer">A fictional community game. Territory is not a political claim, and no member locations are shown.</p>
    </header>
  );
}

export function Ticker({ headlines }: { headlines: string[] }) {
  const items = headlines.length ? headlines : ["The Grand Line waits for its next big story"];
  const run = items.map((headline, n) => <span key={n}>{headline}<i aria-hidden="true">◆</i></span>);
  return (
    <div className="ticker" role="marquee" aria-label="Breaking headlines">
      <strong><span className="live-dot" />Breaking</strong>
      <div className="ticker-window">
        <div className="ticker-track" style={{ animationDuration: `${Math.max(items.length * 9, 18)}s` }}>
          <div>{run}</div>
          <div aria-hidden="true">{run}</div>
        </div>
      </div>
    </div>
  );
}

function SectionHead({ id, letter, kicker, title, deck }: { id: string; letter: string; kicker: string; title: string; deck: string }) {
  return (
    <header className="section-head" id={id}>
      <span className="section-letter">{letter}</span>
      <div>
        <p className="kicker">{kicker}</p>
        <h2>{title}</h2>
        <p className="deck">{deck}</p>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="colophon">
      <NewsCoo />
      <p>Printed on Morgans' sky island and dropped by News Coo across all four Blues.<br />All stories are written by play. No coo was harmed.</p>
    </footer>
  );
}

// -------------------------------------------------------------- front page

type Numbers = { claimed: number; contested: number; crews: number; fights: number; posters: number };

export function FrontPage({ news, chart, numbers, status }: { news: Article[]; chart: Countries | null; numbers: Numbers; status: string }) {
  const [lead, ...rest] = news;
  return (
    <section className="front" id="a1" aria-label="Front page">
      <article className="lead">
        {lead ? <>
          <p className="kicker">{CATEGORIES[lead.category] ?? lead.category} · Extra! Extra!</p>
          <h2 className="lead-headline">{lead.headline}</h2>
          <p className="byline">By <b>Big News Morgans</b> · {formatDate(lead.published_at, "long")}</p>
          <p className="lead-body">{lead.body}</p>
        </> : <>
          <p className="kicker">From the editor</p>
          <h2 className="lead-headline">The presses are warm and the page is blank</h2>
          <p className="lead-body">Nothing has happened on this server's seas yet. Somebody go <code>/sail</code> and give Morgans a story.</p>
        </>}
        <SeaChart chart={chart} status={status} />
      </article>
      <aside className="rail">
        <WeekInNumbers {...numbers} />
        <Dispatches articles={rest.slice(0, 8)} />
      </aside>
    </section>
  );
}

function SeaChart({ chart, status }: { chart: Countries | null; status: string }) {
  const [selected, setSelected] = useState<CountryProperties | null>(null);
  const layer = useMemo(() => chart ? <TerritoryLayer data={chart} onSelect={setSelected} /> : null, [chart]);
  return (
    <figure className="sea-chart">
      <div className="chart-frame">
        <Chart className="map" mapStyle={CHART_STYLE} bounds={WORLD} label="Territory chart of the world">{layer}</Chart>
        {!chart && <p className="chart-status">{status || "Unrolling the chart…"}</p>}
        {selected && <TerritoryCard territory={selected} onClose={() => setSelected(null)} />}
      </div>
      <figcaption>
        <span><b>Fig. 1</b> The seas this week. Tap a country for its ruler.</span>
        <span className="legend">
          <span><i style={{ background: SEA.government }} />World Government</span>
          <span><i style={{ background: SEA.contested }} />Contested</span>
          <span><i style={{ background: SEA.alliance }} />Alliance</span>
          <span><i className="crew-swatch" />Pirate crew colors</span>
        </span>
      </figcaption>
    </figure>
  );
}

function TerritoryLayer({ data, onSelect }: { data: Countries; onSelect: (properties: CountryProperties) => void }) {
  const map = useMapInstance();
  if (!map) return null;
  return (
    <MapGeoJSON
      map={map}
      data={data}
      fillPaint={{ "fill-color": ["coalesce", ["get", "territoryColor"], SEA.government], "fill-opacity": 0.92 }}
      linePaint={{ "line-color": "#5b4a2e", "line-width": 0.6, "line-opacity": 0.8 }}
      onClick={(feature) => onSelect(feature.properties as CountryProperties)}
    />
  );
}

function TerritoryCard({ territory, onClose }: { territory: CountryProperties; onClose: () => void }) {
  const record = territory.territory;
  return (
    <section className="territory-card" aria-live="polite">
      <button className="close" onClick={onClose} aria-label="Close">×</button>
      <p className="kicker">{record ? record.state.replaceAll("_", " ") : "World Government"}</p>
      <h3>{territory.NAME ?? "Uncharted waters"}</h3>
      {record && record.state !== "world_government" ? (
        <dl>
          <dt>Ruled by</dt><dd>{record.flag ? <img className="flag-thumb" src={record.flag} alt="" /> : <i className="dot" style={{ background: record.crew_color }} />}{record.crew ?? "Nobody yet"}</dd>
          <dt>Influence</dt><dd>{record.score.toFixed(0)}</dd>
          <dt>Public representatives</dt><dd>{record.opted_in_representatives}</dd>
        </dl>
      ) : <p>No crew holds it. Run <code>/country affiliate</code>, then <code>/sail</code> to push your influence here.</p>}
    </section>
  );
}

function WeekInNumbers({ claimed, contested, crews, fights, posters }: Numbers) {
  const rows: [string, number][] = [["Countries claimed", claimed], ["Contested", contested], ["Crews afloat", crews], ["Fights brewing", fights], ["Posters out", posters]];
  return (
    <section className="numbers" aria-label="The week in numbers">
      <p className="box-title">The Week in Numbers</p>
      <dl>{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </section>
  );
}

function Dispatches({ articles }: { articles: Article[] }) {
  return (
    <section className="dispatches" aria-label="Latest dispatches">
      <p className="box-title"><img src={newsCoo} alt="" />Latest Dispatches</p>
      {articles.length ? articles.map((article) => (
        <details key={article.slug} className="dispatch">
          <summary>
            <span className="kicker">{CATEGORIES[article.category] ?? article.category} · {formatDate(article.published_at)}</span>
            <span className="dispatch-headline">{article.headline}</span>
          </summary>
          <p>{article.body}</p>
        </details>
      )) : <p className="quiet">More news when the crews make some.</p>}
    </section>
  );
}

// ------------------------------------------------------------------ sports

export function Arena({ live, recent, now }: { live: Fight[]; recent: Fight[]; now: number }) {
  return (
    <section className="page-section">
      <SectionHead id="b1" letter="B1" kicker="Sports" title="The Davy Back Arena" deck="Crews rally sailors into the Donut Race, the Groggy Ring and Combat. Best of three takes the stakes." />
      <div className="arena">
        <div>
          <p className="box-title">On the card</p>
          {live.length ? live.map((fight) => <FightCard key={fight.id} fight={fight} now={now} />) : <p className="quiet">Quiet seas, with no fights brewing. A captain only needs <code>/davy challenge</code>.</p>}
        </div>
        <div>
          <p className="box-title">Box scores</p>
          {recent.length ? recent.map((fight) => <BoxScore key={fight.id} fight={fight} />) : <p className="quiet">No fights settled yet. History is unwritten.</p>}
        </div>
      </div>
    </section>
  );
}

function FightCard({ fight, now }: { fight: Fight; now: number }) {
  const pending = fight.state === "pending";
  return (
    <article className="fight-card">
      <p className="fight-meta"><b>Bout #{fight.id}</b><span>{STAKES[fight.stake] ?? fight.stake}</span>{fight.mandatory && <span className="flag-chip">⚡ Mandatory defence</span>}</p>
      <div className="versus">
        <CrewName side={fight.challenger} />
        <span className="vs" aria-label="versus">VS</span>
        <CrewName side={fight.defender} />
      </div>
      {pending ? (
        <p className="fight-clock">🤝 Awaiting the defender's answer. The challenge lapses <b>{countdown(fight.expires_at, now)}</b>.</p>
      ) : <>
        <p className="fight-clock">⏳ Games begin <b>{countdown(fight.prepare_until, now)}</b>. Sailors on deck:</p>
        <RallyRow side={fight.challenger} count={fight.rallied[0]} max={fight.equalized_size} />
        <RallyRow side={fight.defender} count={fight.rallied[1]} max={fight.equalized_size} />
      </>}
    </article>
  );
}

function CrewName({ side }: { side: Side }) {
  return <span className="crew-name"><i className="dot" style={{ background: side.color }} />{side.name}</span>;
}

function RallyRow({ side, count, max }: { side: Side; count: number; max: number }) {
  const slots = Math.max(max, 1);
  return (
    <div className="rally" aria-label={`${side.name}: ${count} of ${slots} sailors rallied`}>
      <span>{side.name}</span>
      <span className="slots">{Array.from({ length: slots }, (_, n) => <i key={n} style={n < count ? { background: side.color } : undefined} className={n < count ? "on" : ""} />)}</span>
      <b>{count}/{slots}</b>
    </div>
  );
}

function BoxScore({ fight }: { fight: Fight }) {
  const winner = fight.winner;
  if (!winner) return null;
  const loser = winner.name === fight.challenger.name ? fight.defender : fight.challenger;
  const rounds = fight.rounds ?? [];
  return (
    <table className="box-score">
      <caption>Bout #{fight.id} · {STAKES[fight.stake] ?? fight.stake} · {formatDate(fight.completed_at)}</caption>
      <thead>
        <tr>
          <th scope="col">Crew</th>
          {rounds.length ? rounds.map((round, n) => <th scope="col" key={n} title={round.game} aria-label={round.game}>{round.game.split(" ")[0]}</th>) : <th scope="col">Ref</th>}
          <th scope="col">Final</th>
        </tr>
      </thead>
      <tbody>
        {[winner, loser].map((side) => (
          <tr key={side.name} className={side === winner ? "won" : ""}>
            <th scope="row"><CrewName side={side} /></th>
            {rounds.length ? rounds.map((round, n) => <td key={n}>{round.winner === side.name ? "●" : "○"}</td>) : <td>{side === winner ? "●" : "○"}</td>}
            <td className="final">{side === winner ? "W" : "L"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ----------------------------------------------------------------- markets

export function Exchange({ crews, total }: { crews: Crew[]; total: number }) {
  return (
    <section className="page-section">
      <SectionHead id="c1" letter="C1" kicker="Markets" title="The Pirate Exchange" deck="Crews ranked by war chest, then Davy Back wins. Levels are earned in battle, never bought." />
      {crews.length ? (
        <div className="exchange-wrap">
          <table className="exchange">
            <thead>
              <tr><th scope="col">#</th><th scope="col">Crew</th><th scope="col" className="wide">Rank</th><th scope="col" className="num">War chest</th><th scope="col" className="num">Record</th><th scope="col" className="wide num">Aboard</th><th scope="col" className="wide">Status</th></tr>
            </thead>
            <tbody>
              {crews.map((crew, n) => (
                <tr key={crew.name}>
                  <td className="pos">{n === 0 ? "👑" : n + 1}</td>
                  <th scope="row">
                    <span className="crew-cell">
                      <span className="crew-flag" style={{ background: crew.color }}>{crew.flag ? <img src={crew.flag} alt="" /> : null}</span>
                      <span><b>{crew.name}</b><small className="narrow-only">{LEVELS[crew.level] ?? crew.level} · {crew.roster}/{crew.capacity} aboard</small></span>
                    </span>
                  </th>
                  <td className="wide"><span className={`level level-${crew.level}`}>{LEVELS[crew.level] ?? crew.level}</span></td>
                  <td className="num chest">{berries(crew.chest)}</td>
                  <td className="num">{crew.wins}–{crew.losses}</td>
                  <td className="wide num">{crew.roster}/{crew.capacity}</td>
                  <td className="wide crew-status">{STATES[crew.state] ?? crew.state}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {total > crews.length && <p className="quiet">…and {total - crews.length} more crews trading below the fold.</p>}
        </div>
      ) : <p className="quiet">The exchange opens when the first captain runs <code>/crew claim</code>.</p>}
    </section>
  );
}

// ------------------------------------------------------------------ wanted

export function WantedBoard({ bounties }: { bounties: Bounty[] }) {
  return (
    <section className="page-section">
      <SectionHead id="d1" letter="D1" kicker="By order of the World Government" title="Wanted: Dead or Alive" deck="Bounties are earned by deeds. Every new title gets a fresh poster and a front page." />
      <ol className="ladder" aria-label="Bounty titles">{TITLES.map(([name, floor]) => <li key={name}><b>{name}</b><span>{floor}</span></li>)}</ol>
      <div className="board">
        {bounties.length ? bounties.slice(0, 8).map((bounty) => <WantedPoster key={bounty.id ?? bounty.member_name} bounty={bounty} />) : <p className="quiet">No posters on the wall. Suspiciously peaceful…</p>}
      </div>
    </section>
  );
}

function WantedPoster({ bounty }: { bounty: Bounty }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [faceBroken, setFaceBroken] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const render = async () => {
      try {
        await document.fonts.load(`700 100px "Scheherazade New"`);
      } catch {
        /* fall back to serif */
      }
      let photo: HTMLImageElement | null = null;
      if (bounty.avatar_url && !faceBroken) {
        photo = new Image();
        await new Promise<void>((resolve) => {
          photo!.onload = () => resolve();
          photo!.onerror = () => {
            setFaceBroken(true);
            resolve();
          };
          photo!.src = bounty.avatar_url!;
        });
      }
      if (!cancelled && canvasRef.current) drawPoster(canvasRef.current, { member_name: bounty.member_name, amount: bounty.amount, photo });
    };
    render();
    return () => {
      cancelled = true;
    };
  }, [bounty.member_name, bounty.amount, bounty.avatar_url, faceBroken]);

  return (
    <figure className="poster">
      <canvas ref={canvasRef} width={800} height={1100} aria-label={`Wanted poster: ${bounty.member_name}, ${berries(bounty.amount)}`} />
      <figcaption>
        {bounty.title && <b>{bounty.title} · {shortBerries(bounty.amount)}</b>}
        <span>{bounty.reason}</span>
      </figcaption>
    </figure>
  );
}

// ------------------------------------------------------------- classifieds

const STEPS: [string, string, ReactNode][] = [
  ["Raise a flag", "Claim a canon crew or found your own. Everyone starts a Rookie.", <><code>/crew claim</code> <code>/crew create</code> <code>/crew join</code></>],
  ["Sail every day", "East Blue always pays a little. The Grand Line pays more and fails 30% of the time. The New World pays big, fails 60%, and hides jackpots. Daily streaks are worth up to ×1.5.", <code>/sail</code>],
  ["Fight Davy Back", "Stake berries, a sailor or your pride. Rally into three games; 3, 8 and 15 wins promote the crew.", <><code>/davy challenge</code> <code>/davy rally</code></>],
  ["Take the map", "Pick a country once. Good voyages add influence, and 100 influence with a representative aboard takes it at the weekly close.", <code>/country affiliate</code>],
  ["Keep your word", "Make a private boycott pledge and renew it daily for bounty. Only you ever see what you pledged.", <><code>/pledge take</code> <code>/pledge keep</code></>],
];

const SMALL_ADS = [
  ["FOR SALE", "Log Pose, lightly used. Points mostly at islands. ฿300 or best offer."],
  ["LOST", "Sense of direction. Last seen with a green-haired swordsman. Do not ask him for help finding it."],
  ["HELP WANTED", "Cook for a crew whose captain eats for ten. Must fight with feet only."],
  ["NOTICE", "The Marines would like their ship back. No questions asked."],
];

export function Classifieds() {
  return (
    <section className="page-section">
      <SectionHead id="e1" letter="E1" kicker="Classifieds" title="Help Wanted on the Grand Line" deck="Every story in this paper was written by play. Here's how to get your name in print." />
      <div className="classifieds">
        <article className="big-ad">
          <p className="ad-top">✦ Adventure guaranteed ✦</p>
          <h3>Sailors Wanted!</h3>
          <p className="ad-sub">No experience needed. Must enjoy danger, berries and fame. Apply in Discord.</p>
          <ol>
            {STEPS.map(([title, body, cmd]) => <li key={title}><h4>{title}</h4><p>{body}</p><p className="cmds">{cmd}</p></li>)}
          </ol>
        </article>
        <div className="small-ads">
          {SMALL_ADS.map(([head, body]) => <p key={head} className="small-ad"><b>{head}.</b> {body}</p>)}
        </div>
      </div>
    </section>
  );
}

function NewsCoo({ flipped = false }: { flipped?: boolean }) {
  return <img className={`news-coo${flipped ? " flipped" : ""}`} src={newsCoo} alt="" aria-hidden="true" />;
}
