import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pycountry
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select

from .db import Session, init_db
from .models import Article, Bounty, CountryAffiliation, ServerCrew, TerritoryHistory


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Morgans World News", version="0.1.0", lifespan=lifespan)
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")

DISCLAIMER = "Fictional community game data only. Territory states are not political or legal claims. No precise location data is collected or published."

CHOPPER_POSTER = {
    "member_name": "Tony Tony Chopper",
    "amount": 1000,
    "reason": "Mistaken for the crew's pet. Do not be fooled — the antlers are real.",
    "issued_at": None,
}


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/api/territories")
async def territories(guild_id: int = Query(...)):
    async with Session() as db:
        latest = (
            select(
                TerritoryHistory.country_code,
                func.max(TerritoryHistory.changed_at).label("changed"),
            )
            .where(TerritoryHistory.guild_id == guild_id)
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


@app.get("/api/bounties")
async def bounties(guild_id: int | None = Query(None)):
    rows = []
    if guild_id is not None:
        async with Session() as db:
            rows = (
                await db.scalars(
                    select(Bounty)
                    .where(Bounty.guild_id == guild_id, Bounty.active)
                    .order_by(Bounty.amount.desc())
                    .limit(10)
                )
            ).all()
    posters = [dict(CHOPPER_POSTER)] + [
        {
            "id": x.id,
            "member_name": x.member_name,
            "amount": x.amount,
            "reason": x.reason,
            "avatar_url": x.avatar_url,
            "issued_at": x.issued_at,
        }
        for x in rows
    ]
    return {"disclaimer": DISCLAIMER, "bounties": posters}


class FlagSubmission(BaseModel):
    guild_id: int
    crew_name: str
    country_name: str
    flag_url: str | None = None
    color: str | None = None


@app.post("/api/flags")
async def submit_flag(submission: FlagSubmission):
    crew_name = submission.crew_name.strip()
    if not 2 <= len(crew_name) <= 60:
        raise HTTPException(400, "Crew name must be between 2 and 60 characters.")
    try:
        country = pycountry.countries.lookup(submission.country_name.strip())
    except LookupError:
        raise HTTPException(400, "Unknown country — try an English name like 'Japan'.")
    color = (submission.color or "").strip()
    if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise HTTPException(400, "Color must be a hex value like #10b981.")
    flag_url = (submission.flag_url or "").strip() or None
    if flag_url and not flag_url.startswith(("http://", "https://")):
        raise HTTPException(400, "Flag URL must start with http:// or https://.")
    async with Session() as db:
        crew = await db.scalar(
            select(ServerCrew).where(
                ServerCrew.guild_id == submission.guild_id,
                func.lower(ServerCrew.name) == crew_name.casefold(),
            )
        )
        if crew is None:
            crew = ServerCrew(
                guild_id=submission.guild_id,
                name=crew_name,
                captain_user_id=0,
                captain_name="Website",
                provisional_until=datetime.now(UTC) + timedelta(days=7),
            )
            db.add(crew)
            await db.flush()
        if flag_url:
            crew.jolly_roger_url = flag_url
        if color:
            crew.color = color
        db.add(
            TerritoryHistory(
                guild_id=submission.guild_id,
                country_code=country.alpha_2,
                state="pirate_territory",
                crew_id=crew.id,
                score=100,
            )
        )
        slug = f"flag-{country.alpha_2.lower()}-{int(datetime.now(UTC).timestamp())}"
        db.add(
            Article(
                guild_id=submission.guild_id,
                slug=slug,
                headline=f"BIG NEWS! {crew.name.upper()} RAISES ITS FLAG OVER {country.name.upper()}!",
                body=(
                    f"{crew.name} planted its jolly roger over {country.name}. "
                    "Fictional server game territory — never a real-world claim."
                ),
                category="territory",
                crew_id=crew.id,
                country_code=country.alpha_2,
                published=True,
                published_at=datetime.now(UTC),
            )
        )
        await db.commit()
    return {
        "ok": True,
        "crew": crew.name,
        "country_code": country.alpha_2,
        "disclaimer": DISCLAIMER,
    }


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
