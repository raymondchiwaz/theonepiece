import { useCallback, useEffect, useRef, useState } from "react";
import type { FeatureCollection, Geometry, GeoJsonProperties } from "geojson";

export type Territory = {
  country_code: string;
  state: string;
  score: number;
  crew: string | null;
  crew_color: string;
  flag?: string | null;
  opted_in_representatives: number;
};

export type Article = {
  slug: string;
  headline: string;
  body: string;
  category: string;
  country_code: string | null;
  published_at: string;
};

export type Bounty = {
  id?: number;
  member_name: string;
  amount: number;
  title?: string;
  reason: string;
  avatar_url?: string | null;
};

export type Side = { name: string; color: string };

export type Crew = {
  name: string;
  color: string;
  flag: string | null;
  level: string;
  state: string;
  wins: number;
  losses: number;
  chest: number;
  roster: number;
  capacity: number;
};

export type Fight = {
  id: number;
  challenger: Side;
  defender: Side;
  stake: string;
  state: string;
  mandatory: boolean;
  equalized_size: number;
  rallied: [number, number];
  prepare_until: string | null;
  expires_at: string;
  winner?: Side;
  completed_at?: string;
  rounds?: { game: string; winner: string }[];
};

export type World = { crews: Crew[]; crew_count: number; live_fights: Fight[]; recent_fights: Fight[] };

export type CountryProperties = GeoJsonProperties & {
  ISO_A2_EH?: string;
  NAME?: string;
  territory?: Territory;
  territoryColor?: string;
};

export type Countries = FeatureCollection<Geometry, CountryProperties>;

// Natural Earth 1:110m: ~0.8 MB instead of the ~15 MB high-detail set, plenty for a world chart.
const COUNTRY_GEOJSON = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_admin_0_countries.geojson";
const GUILD_STORAGE_KEY = "morgans-guild-id";
export const EMPTY_WORLD: World = { crews: [], crew_count: 0, live_fights: [], recent_fights: [] };

export const LEVELS: Record<string, string> = { rookie: "Rookie", grand_line: "Grand Line", supernova: "Supernova", emperor: "Emperor" };
export const STATES: Record<string, string> = { provisional: "🐣 Provisional", active: "⚓ Active", vulnerable: "🎯 Vulnerable", recovery: "🩹 Recovering" };
export const STAKES: Record<string, string> = { berries: "💰 Berries", crew_member: "🩸 A crew member", bragging_rights: "🎺 Bragging rights" };
export const CATEGORIES: Record<string, string> = { davy_back: "Sports", territory: "World", crew: "Crews", bounty: "Wanted", pledge: "A pirate's word" };
export const SEA = { government: "#e4d5ac", contested: "#d9822b", alliance: "#7c5cc4" };

function readSavedGuild() {
  try {
    return localStorage.getItem(GUILD_STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

function saveGuild(id: string) {
  try {
    localStorage.setItem(GUILD_STORAGE_KEY, id);
  } catch {
    /* private window: the edition just won't be remembered */
  }
}

export function useEdition() {
  const [guildId, setGuildId] = useState("");
  const [hasDefault, setHasDefault] = useState(false);
  const [news, setNews] = useState<Article[]>([]);
  const [bounties, setBounties] = useState<Bounty[]>([]);
  const [world, setWorld] = useState<World>(EMPTY_WORLD);
  const [chart, setChart] = useState<Countries | null>(null);
  const [status, setStatus] = useState("Stopping the presses…");
  const [loaded, setLoaded] = useState(false);
  const countries = useRef<Promise<Countries> | null>(null);

  const load = useCallback(async (id: string, quiet = false) => {
    const guild = id.trim();
    if (!guild) {
      setStatus("Pick a server edition to read.");
      return;
    }
    if (!quiet) setStatus("Fetching the latest edition…");
    const q = `guild_id=${encodeURIComponent(guild)}`;
    try {
      const [territories, articles, standings, posters] = await Promise.all([
        fetch(`/api/territories?${q}`),
        fetch(`/api/news?${q}`),
        fetch(`/api/world?${q}`),
        fetch(`/api/bounties?${q}`),
      ]);
      if (!territories.ok || !articles.ok || !standings.ok) throw new Error("That edition couldn't be found. Check the server ID.");
      const territoryPayload = await territories.json() as { territories: Territory[] };
      setNews(await articles.json() as Article[]);
      setWorld(await standings.json() as World);
      if (posters.ok) setBounties((await posters.json() as { bounties: Bounty[] }).bounties);
      setLoaded(true);
      setStatus("");
      try {
        countries.current ??= fetch(COUNTRY_GEOJSON).then((r) => {
          if (!r.ok) throw new Error();
          return r.json() as Promise<Countries>;
        });
        setChart(paintTerritories(await countries.current, territoryPayload.territories));
      } catch {
        countries.current = null;
        setStatus("The chart-maker is late: map shapes didn't download. Everything else is current.");
      }
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "That edition couldn't be loaded.");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      let fallback: string | null = null;
      try {
        const response = await fetch("/api/config");
        if (response.ok) fallback = (await response.json() as { default_guild_id: string | null }).default_guild_id;
      } catch {
        /* no config: readers pick an edition */
      }
      if (cancelled) return;
      setHasDefault(Boolean(fallback));
      const start = readSavedGuild() || fallback || "";
      setGuildId(start);
      if (start) load(start);
      else setStatus("Pick a server edition to read.");
    })();
    return () => {
      cancelled = true;
    };
  }, [load]);

  useEffect(() => {
    if (!guildId) return;
    const timer = setInterval(() => load(guildId, true), 60_000);
    return () => clearInterval(timer);
  }, [guildId, load]);

  const switchEdition = useCallback((id: string) => {
    const guild = id.trim();
    saveGuild(guild);
    setGuildId(guild);
    load(guild);
  }, [load]);

  return { guildId, hasDefault, news, bounties, world, chart, status, loaded, switchEdition };
}

function paintTerritories(countries: Countries, territories: Territory[]): Countries {
  const records = new Map(territories.map((record) => [record.country_code, record]));
  return {
    ...countries,
    features: countries.features.map((feature) => {
      const territory = records.get(feature.properties?.ISO_A2_EH ?? "");
      const territoryColor = !territory || territory.state === "world_government"
        ? SEA.government
        : territory.state === "contested" ? SEA.contested : territory.state === "alliance_sphere" ? SEA.alliance : territory.crew_color;
      return { ...feature, properties: { ...feature.properties, territory, territoryColor } };
    }),
  };
}

export function useNow(ms = 30_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(timer);
  }, [ms]);
  return now;
}

export function countdown(target: string | null, now: number) {
  const diff = target ? Date.parse(target) - now : 0;
  if (!(diff > 0)) return "any moment now";
  const hours = Math.floor(diff / 3_600_000);
  const minutes = Math.floor((diff % 3_600_000) / 60_000);
  return hours ? `in ${hours}h ${minutes}m` : `in ${Math.max(minutes, 1)}m`;
}

export function berries(value: number) {
  return `฿${value.toLocaleString()}`;
}

export function shortBerries(value: number) {
  if (value >= 1e9) return `฿${(value / 1e9).toFixed(1)}B`;
  if (value >= 1e6) return `฿${Math.round(value / 1e6)}M`;
  return berries(value);
}

export function formatDate(value: string | undefined, style: "short" | "long" = "short") {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "Filed today";
  return style === "long"
    ? date.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" })
    : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
