from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select

from .db import Session, init_db
from .models import Article, CountryAffiliation, ServerCrew, TerritoryHistory


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Morgans World News", version="0.1.0", lifespan=lifespan)

DISCLAIMER = "Fictional community game data only. Territory states are not political or legal claims. No precise location data is collected or published."


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/api/territories")
async def territories(guild_id: int = Query(...), season: str = Query(...)):
    async with Session() as db:
        latest = (
            select(
                TerritoryHistory.country_code,
                func.max(TerritoryHistory.changed_at).label("changed"),
            )
            .where(TerritoryHistory.guild_id == guild_id, TerritoryHistory.season == season)
            .group_by(TerritoryHistory.country_code)
            .subquery()
        )
        rows = (
            await db.execute(
                select(TerritoryHistory, ServerCrew)
                .join(
                    latest,
                    (TerritoryHistory.country_code == latest.c.country_code)
                    & (TerritoryHistory.changed_at == latest.c.changed),
                    isouter=False,
                )
                .join(ServerCrew, TerritoryHistory.crew_id == ServerCrew.id, isouter=True)
            )
        ).all()
        result = []
        for h, crew in rows:
            reps = await db.scalar(
                select(func.count())
                .select_from(CountryAffiliation)
                .where(
                    CountryAffiliation.guild_id == guild_id,
                    CountryAffiliation.season == season,
                    CountryAffiliation.country_code == h.country_code,
                    CountryAffiliation.public_consent,
                )
            )
            result.append(
                {
                    "country_code": h.country_code,
                    "state": h.state,
                    "score": h.score,
                    "crew": crew.name if crew else None,
                    "crew_color": crew.color if crew else "#334155",
                    "flag": crew.jolly_roger_url if crew else None,
                    "opted_in_representatives": reps,
                    "last_change": h.changed_at,
                }
            )
    return {"disclaimer": DISCLAIMER, "territories": result}


@app.get("/api/news")
async def news(guild_id: int = Query(...), country: str | None = None):
    async with Session() as db:
        q = (
            select(Article)
            .where(Article.guild_id == guild_id, Article.published)
            .order_by(Article.published_at.desc())
        )
        if country:
            q = q.where(Article.country_code == country.upper())
        rows = (await db.scalars(q.limit(50))).all()
    return [
        {
            "slug": x.slug,
            "headline": x.headline,
            "body": x.body,
            "category": x.category,
            "country_code": x.country_code,
            "published_at": x.published_at,
        }
        for x in rows
    ]


@app.get("/api/news/{slug}")
async def article(slug: str):
    async with Session() as db:
        row = await db.scalar(select(Article).where(Article.slug == slug, Article.published))
    if not row:
        raise HTTPException(404, "Article not found")
    return {
        "headline": row.headline,
        "body": row.body,
        "category": row.category,
        "published_at": row.published_at,
    }


@app.get("/", response_class=HTMLResponse)
async def home():
    return HTML


HTML = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Morgans World News</title><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"><style>
:root{--paper:#f3e8c7;--ink:#18150f;--red:#9f1d20;--navy:#243449}*{box-sizing:border-box}body{margin:0;background:#151515;color:var(--ink);font-family:Georgia,serif}.mast{background:var(--paper);border-bottom:7px double var(--ink);padding:20px;text-align:center}.mast h1{font-size:clamp(2rem,7vw,5rem);line-height:.8;margin:10px;letter-spacing:-.05em}.kicker{color:var(--red);font:bold .75rem system-ui;letter-spacing:.3em}.notice{background:var(--navy);color:white;text-align:center;padding:9px;font:12px system-ui}.layout{display:grid;grid-template-columns:minmax(0,2fr) minmax(300px,1fr);gap:18px;padding:18px;max-width:1500px;margin:auto}.panel{background:var(--paper);border:1px solid #7d7155;box-shadow:4px 4px #000;padding:14px}#map{height:68vh;min-height:480px}.controls{display:flex;gap:8px;margin-bottom:10px}input,button{padding:10px;border:1px solid #514935;background:#fffdf5}button{background:var(--red);color:#fff;font-weight:bold}.story{border-top:1px solid #7d7155;padding:14px 0}.story h3{margin:0}.legend{display:flex;gap:15px;font:12px system-ui;flex-wrap:wrap}.dot{display:inline-block;width:12px;height:12px;margin-right:4px}@media(max-width:800px){.layout{grid-template-columns:1fr}#map{height:55vh}}</style></head><body>
<header class="mast"><div class="kicker">THE WORLD'S ECONOMIC JOURNAL</div><h1>MORGANS WORLD NEWS</h1><div>Truth, spectacle, and the state of the Grand Line</div></header><div class="notice">FICTIONAL COMMUNITY GAME — not a real political claim. No precise member locations are shown.</div>
<main class="layout"><section class="panel"><div class="controls"><input id="guild" placeholder="Discord guild ID"><input id="season" placeholder="Season (e.g. 2026-S1)"><button onclick="loadWorld()">Open world map</button></div><div class="legend"><span><i class="dot" style="background:#334155"></i>World Government</span><span><i class="dot" style="background:#e67e22"></i>Contested</span><span><i class="dot" style="background:#8b5cf6"></i>Alliance</span><span><i class="dot" style="background:#10b981"></i>Pirate territory</span></div><div id="map"></div></section><aside class="panel"><div class="kicker">LATEST DISPATCHES</div><h2>Big News!</h2><div id="news">Enter a guild and season to load public records.</div></aside></main>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script><script>
const map=L.map('map',{minZoom:2}).setView([15,10],2);L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap'}).addTo(map);let layer;
async function loadWorld(){let g=document.querySelector('#guild').value,s=document.querySelector('#season').value;if(!g||!s)return;let [t,n,geo]=await Promise.all([fetch(`/api/territories?guild_id=${g}&season=${encodeURIComponent(s)}`).then(r=>r.json()),fetch(`/api/news?guild_id=${g}`).then(r=>r.json()),fetch('https://raw.githubusercontent.com/datasets/geo-countries/master/data/countries.geojson').then(r=>r.json())]);let by=Object.fromEntries(t.territories.map(x=>[x.country_code,x]));if(layer)map.removeLayer(layer);layer=L.geoJSON(geo,{style:f=>{let x=by[f.properties['ISO3166-1-Alpha-2']],c=!x?'#334155':x.state==='contested'?'#e67e22':x.state==='alliance_sphere'?'#8b5cf6':x.crew_color;return{color:'#ede3c4',weight:1,fillColor:c,fillOpacity:.75}},onEachFeature:(f,l)=>{let x=by[f.properties['ISO3166-1-Alpha-2']];l.bindPopup(`<b>${f.properties.name}</b><br>${x?`${x.state.replaceAll('_',' ')}<br>${x.crew||'World Government'}<br>Influence: ${x.score}<br>Opted-in representatives: ${x.opted_in_representatives}`:'World Government State'}`)}}).addTo(map);document.querySelector('#news').innerHTML=n.length?n.slice(0,10).map(x=>`<article class="story"><h3>${esc(x.headline)}</h3><p>${esc(x.body)}</p></article>`).join(''):'No published news.'}function esc(s){let d=document.createElement('div');d.textContent=s;return d.innerHTML}
</script></body></html>"""
