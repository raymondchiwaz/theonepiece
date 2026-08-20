from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from .db import Session, init_db
from .models import Article, CountryAffiliation, ServerCrew, TerritoryHistory


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Morgans World News", version="0.1.0", lifespan=lifespan)
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")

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
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return HTMLResponse(
        "<h1>Frontend not built</h1><p>Run <code>npm install && npm run build</code> in "
        "<code>frontend/</code>, or start the container build.</p>",
        status_code=503,
    )
