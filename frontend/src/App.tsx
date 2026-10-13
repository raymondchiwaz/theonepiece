import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FeatureCollection, Geometry, GeoJsonProperties } from "geojson";
import { Map, MapGeoJSON, useMapInstance } from "./components/ui/map";
import { drawPoster } from "./poster";
import newsCoo from "./assets/news-coo.png";

type Territory = {
  country_code: string;
  state: string;
  score: number;
  crew: string | null;
  crew_color: string;
  flag?: string | null;
  opted_in_representatives: number;
};

type Article = {
  slug: string;
  headline: string;
  body: string;
  category: string;
  country_code: string | null;
  published_at: string;
};

type Bounty = {
  id?: number;
  member_name: string;
  amount: number;
  reason: string;
  avatar_url?: string | null;
};

type TerritoryProperties = GeoJsonProperties & {
  "ISO3166-1-Alpha-2"?: string;
  name?: string;
  territory?: Territory;
  territoryColor?: string;
};

const COUNTRY_GEOJSON = "https://raw.githubusercontent.com/datasets/geo-countries/master/data/countries.geojson";
const GUILD_STORAGE_KEY = "morgans-guild-id";

export default function App() {
  const [guildId, setGuildId] = useState("");
  const [geojson, setGeojson] = useState<FeatureCollection<Geometry, TerritoryProperties> | null>(null);
  const [news, setNews] = useState<Article[]>([]);
  const [bounties, setBounties] = useState<Bounty[]>([]);
  const [selected, setSelected] = useState<TerritoryProperties | null>(null);
  const [status, setStatus] = useState("Enter your Discord guild ID to open its world.");
  const [flagForm, setFlagForm] = useState({ crew_name: "", country_name: "", flag_url: "", color: "" });
  const [flagStatus, setFlagStatus] = useState("");

  const loadBounties = useCallback(async (id?: string) => {
    try {
      const query = id ? `?guild_id=${encodeURIComponent(id)}` : "";
      const response = await fetch(`/api/bounties${query}`);
      if (!response.ok) return;
      const payload = await response.json() as { bounties: Bounty[] };
      setBounties(payload.bounties);
    } catch {
      /* keep whatever is on the wall */
    }
  }, []);

  const loadWorld = useCallback(async (id: string, quiet = false) => {
    if (!id.trim()) {
      setStatus("Enter your Discord guild ID to open its world.");
      return;
    }
    setStatus("Loading territory records…");
    try {
      const [territoryResponse, newsResponse] = await Promise.all([
        fetch(`/api/territories?guild_id=${encodeURIComponent(id.trim())}`),
        fetch(`/api/news?guild_id=${encodeURIComponent(id.trim())}`),
      ]);
      if (!territoryResponse.ok || !newsResponse.ok) throw new Error("Could not load public records.");
      const territoryPayload = await territoryResponse.json() as { territories: Territory[] };
      const newsPayload = await newsResponse.json() as Article[];
      setNews(newsPayload);
      loadBounties(id.trim());
      try {
        const countriesResponse = await fetch(COUNTRY_GEOJSON);
        if (!countriesResponse.ok) throw new Error();
        const countries = await countriesResponse.json() as FeatureCollection<Geometry, TerritoryProperties>;
        const records = new globalThis.Map(territoryPayload.territories.map((record) => [record.country_code, record]));
        setGeojson({
          ...countries,
          features: countries.features.map((feature) => {
            const code = feature.properties?.["ISO3166-1-Alpha-2"];
            const territory = code ? records.get(code) : undefined;
            return {
              ...feature,
              properties: {
                ...feature.properties,
                territory,
                territoryColor: territory
                  ? territory.state === "contested"
                    ? "#e67e22"
                    : territory.state === "alliance_sphere"
                      ? "#8b5cf6"
                      : territory.crew_color
                  : "#334155",
              },
            };
          }),
        });
      } catch {
        setStatus("Map shapes could not be downloaded — news and posters still loaded.");
        return;
      }
      if (!quiet) setStatus(territoryPayload.territories.length ? "World map updated." : "No claimed territory yet — World Government shown by default.");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Could not load public records.");
    }
  }, [loadBounties]);

  useEffect(() => {
    loadBounties();
    const saved = localStorage.getItem(GUILD_STORAGE_KEY);
    if (saved) {
      setGuildId(saved);
      loadWorld(saved);
    }
  }, [loadWorld, loadBounties]);

  const openWorld = () => {
    localStorage.setItem(GUILD_STORAGE_KEY, guildId.trim());
    loadWorld(guildId);
  };

  const submitFlag = async () => {
    if (!guildId.trim()) {
      setFlagStatus("Open your world first (enter a guild ID above).");
      return;
    }
    setFlagStatus("Hoisting the flag…");
    try {
      const response = await fetch("/api/flags", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...flagForm, flag_url: flagForm.flag_url || undefined, color: flagForm.color || undefined, guild_id: Number(guildId.trim()) }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "Could not raise the flag.");
      setFlagStatus(`The world saw it! ${payload.crew} now holds ${payload.country_code}.`);
      setFlagForm({ crew_name: "", country_name: "", flag_url: "", color: "" });
      await loadWorld(guildId.trim(), true);
      setStatus("World map updated.");
    } catch (error) {
      setFlagStatus(error instanceof Error ? error.message : "Could not raise the flag.");
    }
  };

  const mapContent = useMemo(() => geojson ? <TerritoryLayer data={geojson} onSelect={setSelected} /> : null, [geojson]);
  const claimed = geojson?.features.filter((feature) => feature.properties?.territory).length ?? 0;
  const contested = geojson?.features.filter((feature) => feature.properties?.territory?.state === "contested").length ?? 0;
  const lead = news[0];

  return (
    <main id="front-page">
      <header className="masthead">
        <div className="masthead-meta"><span>WORLD GOVERNMENT PRESS OFFICE</span><span>GRAND LINE EDITION</span><span>PRICE: 1,000 BERRIES</span></div>
        <div className="brand-lockup"><NewsCoo /><div><p>THE WORLD'S ECONOMIC JOURNAL</p>
        <h1>MORGANS WORLD NEWS</h1>
        <span>Truth, spectacle, and the state of the Grand Line</span></div><NewsCoo flipped /></div>
        <nav className="section-nav" aria-label="Journal sections">
          <a href="#front-page">FRONT PAGE</a>
          <a href="#world-map">WORLD MAP</a>
          <a href="#bounties">BOUNTIES</a>
          <a href="#raise-your-flag">RAISE YOUR FLAG</a>
        </nav>
      </header>
      <div className="notice">FICTIONAL COMMUNITY GAME — territory states are not political claims. No precise member locations are shown.</div>
      <div className="ticker"><strong><span className="live-dot" /> BREAKING</strong><span>{lead?.headline ?? "The Grand Line waits for its next big story"}</span><span className="ticker-arrow">◆ ◆ ◆</span></div>
      <section className="layout">
        <div className="panel world-panel" id="world-map">
          <div className="section-kicker"><CompassIcon /> THE WORLD AT A GLANCE <span className="rule" /></div>
          <div className="world-intro"><div><h2>Map of Influence</h2><p>Every flag, faction, and flashpoint reported across your server.</p></div><div className="edition-stamp">SPECIAL<br /><b>EDITION</b></div></div>
          <div className="controls">
            <label>Discord guild ID<input value={guildId} onChange={(event) => setGuildId(event.target.value)} placeholder="e.g. 1053658994675302491" inputMode="numeric" /></label>
            <button type="button" onClick={openWorld}>Open world map</button>
          </div>
          <div className="market-strip"><Metric label="CLAIMED" value={claimed} icon="⚑" /><Metric label="CONTESTED" value={contested} icon="⚔" /><Metric label="DISPATCHES" value={news.length} icon="✉" /><Metric label="POSTERS" value={bounties.length} icon="☠" /></div>
          <div className="legend"><span><i className="government" />World Government</span><span><i className="contested" />Contested</span><span><i className="alliance" />Alliance</span><span><i className="pirate" />Pirate territory</span></div>
          <p className="status" role="status">{status}</p>
          <Map className="map">{mapContent}</Map>
        </div>
        <aside className="panel sidebar">
          <div className="coo-badge"><NewsCoo /><div><p className="eyebrow">MORGAN'S DESK</p><strong>BIG NEWS!</strong></div></div>
          {lead && <section className="lead-story"><span className="lead-label">EXTRA! EXTRA!</span><h2>{lead.headline}</h2><p>{lead.body}</p><small>{lead.category} · {formatDate(lead.published_at)}</small></section>}
          <div className="dispatch-heading"><p className="eyebrow">LATEST DISPATCHES</p><span>✦</span></div>
          {selected && <TerritoryCard territory={selected} onClose={() => setSelected(null)} />}
          {news.length ? news.slice(1, 10).map((article) => <article className="story" key={article.slug}><div className="story-mark"><CooIcon /></div><div><h3>{article.headline}</h3><p>{article.body}</p><small>{article.category} · {formatDate(article.published_at)}</small></div></article>) : <p className="empty">Open a world to load published news.</p>}
          <div className="dispatch-heading" id="bounties"><p className="eyebrow">WANTED — DEAD OR ALIVE</p><span>☠</span></div>
          {bounties.length ? bounties.map((b, index) => (
            <WantedPoster key={b.id ?? b.member_name} bounty={b} featured={index === 0} />
          )) : <p className="empty">No posters on the wall. Suspiciously peaceful…</p>}
          <div className="dispatch-heading" id="raise-your-flag"><p className="eyebrow">RAISE YOUR FLAG</p><span>⚑</span></div>
          <form className="flag-form" onSubmit={(event) => { event.preventDefault(); submitFlag(); }}>
            <p className="flag-hint">Plant your jolly roger on the world map. Your crew's flag flies over the country you claim.</p>
            <label>Crew name<input required minLength={2} maxLength={60} value={flagForm.crew_name} onChange={(event) => setFlagForm({ ...flagForm, crew_name: event.target.value })} placeholder="Red Hair Pirates" /></label>
            <label>Country to claim<input required value={flagForm.country_name} onChange={(event) => setFlagForm({ ...flagForm, country_name: event.target.value })} placeholder="Brazil" /></label>
            <details>
              <summary>Optional: flag image &amp; color</summary>
              <label>Flag image URL<input value={flagForm.flag_url} onChange={(event) => setFlagForm({ ...flagForm, flag_url: event.target.value })} placeholder="https://…" type="url" /></label>
              <label>Crew color<input type="color" value={flagForm.color || "#9f1d20"} onChange={(event) => setFlagForm({ ...flagForm, color: event.target.value })} /></label>
            </details>
            <button type="submit">HOIST THE FLAG</button>
          </form>
          <p className="status" role="status">{flagStatus}</p>
        </aside>
      </section>
      <footer className="journal-footer"><NewsCoo /><span>THE WORLD ECONOMIC JOURNAL · ALL THE NEWS FIT TO FLY</span><span>ISSUED FROM MORGAN'S SKY ISLAND</span></footer>
    </main>
  );
}

function formatDate(value: string) {
  if (!value) return "Filed today";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Filed today" : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function Metric({ label, value, icon }: { label: string; value: number | string; icon: string }) {
  return <div className="metric"><span className="metric-icon">{icon}</span><span><small>{label}</small><b>{value}</b></span></div>;
}

function CompassIcon() {
  return <svg className="compass-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="m15.8 8.2-2.2 5.4-5.4 2.2 2.2-5.4 5.4-2.2Z" /><circle cx="12" cy="12" r="1" /></svg>;
}

function CooIcon() {
  return <svg className="coo-icon" viewBox="0 0 32 32" aria-hidden="true"><path d="M5 23c5-2 7-6 7-12 0-4 3-7 7-7 4 0 7 3 7 7 0 2-1 4-2 5 3 0 5 2 6 5-4-1-7 0-10 3-4 3-9 3-15-1Z" /><path d="m20 5 5-3-1 5M15 12h.1M11 23l-3 5m14-5 3 4" /></svg>;
}

function SkullIcon() {
  return <svg className="coo-icon skull-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a8 8 0 0 0-8 8c0 2.9 1.6 5.4 4 6.8V20a2 2 0 0 0 2 2h4a2 2 0 0 0 2-2v-3.2c2.4-1.4 4-3.9 4-6.8a8 8 0 0 0-8-8Z" /><circle cx="9" cy="10" r="1.6" fill="#f3e8c7" stroke="none" /><circle cx="15" cy="10" r="1.6" fill="#f3e8c7" stroke="none" /><path d="M11 14h2l-1 2-1-2Z" fill="#f3e8c7" stroke="none" /></svg>;
}

function NewsCoo({ flipped = false }: { flipped?: boolean }) {
  return <div className={`news-coo${flipped ? " flipped" : ""}`} aria-label="News Coo mascot"><img src={newsCoo} alt="" aria-hidden="true" /><span>NEWS<br />COO</span></div>;
}

function TerritoryLayer({ data, onSelect }: { data: FeatureCollection<Geometry, TerritoryProperties>; onSelect: (properties: TerritoryProperties) => void }) {
  const map = useMapInstance();
  if (!map) return null;
  return <MapGeoJSON map={map} data={data} fillPaint={{ "fill-color": ["coalesce", ["get", "territoryColor"], "#334155"], "fill-opacity": 0.76 }} onClick={(feature) => onSelect(feature.properties as TerritoryProperties)} />;
}

function WantedPoster({ bounty, featured = false }: { bounty: Bounty; featured?: boolean }) {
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
    <article className={`wanted-poster${featured ? " featured" : ""}`}>
      <canvas ref={canvasRef} width={800} height={1100} className="wp-canvas" aria-label={`Wanted poster for ${bounty.member_name}`} />
      <p className="wp-reason">{bounty.reason}</p>
    </article>
  );
}

function TerritoryCard({ territory, onClose }: { territory: TerritoryProperties; onClose: () => void }) {
  const record = territory.territory;
  return (
    <section className="territory-card">
      <button className="close" onClick={onClose} aria-label="Close territory details">×</button>
      <h3>{territory.name ?? "Unknown country"}</h3>
      {record ? <>
        <p className="state">{record.state.replaceAll("_", " ")}</p>
        <dl>
          <dt>Authority</dt><dd>{record.flag ? <img className="flag-thumb" src={record.flag} alt="" /> : null}{record.crew ?? "World Government"}</dd>
          <dt>Influence</dt><dd>{record.score}</dd>
          <dt>Opted-in representatives</dt><dd>{record.opted_in_representatives}</dd>
        </dl>
      </> : <p>World Government state.</p>}
    </section>
  );
}
