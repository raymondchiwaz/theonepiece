from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from .config import settings
from .db import Session, init_db
from .models import (
    Article,
    Bounty,
    CountryAffiliation,
    CrewMember,
    CrewState,
    DavyFight,
    FightState,
    ServerCrew,
    TerritoryHistory,
)
from .voyage import GAMES, title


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
    "title": "Pet (allegedly)",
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
            "title": title(x.amount),
            "reason": x.reason,
            "avatar_url": x.avatar_url,
            "issued_at": x.issued_at,
        }
        for x in rows
    ]
    return {"disclaimer": DISCLAIMER, "bounties": posters}


@app.get("/api/config")
async def config():
    # Discord snowflakes overflow JavaScript numbers, so IDs travel as strings.
    guild = settings().discord_guild_id
    return {"default_guild_id": str(guild) if guild else None}


def _crew_card(crew: ServerCrew, roster: int = 0) -> dict:
    return {
        "name": crew.name,
        "color": crew.color,
        "flag": crew.jolly_roger_url,
        "level": crew.level,
        "state": crew.state,
        "wins": crew.wins,
        "losses": crew.losses,
        "chest": crew.weekly_bp,
        "roster": roster,
        "capacity": crew.capacity,
    }


@app.get("/api/world")
async def world(guild_id: int = Query(...)):
    """Crew standings and the Davy Back arena. Aggregates only: no user IDs, no rally strategy."""
    async with Session() as db:
        crews = (
            await db.scalars(
                select(ServerCrew)
                .where(ServerCrew.guild_id == guild_id, ServerCrew.state != CrewState.DISBANDED)
                .order_by(ServerCrew.weekly_bp.desc(), ServerCrew.wins.desc())
            )
        ).all()
        rosters = dict(
            (
                await db.execute(
                    select(CrewMember.crew_id, func.count())
                    .where(CrewMember.guild_id == guild_id, CrewMember.active)
                    .group_by(CrewMember.crew_id)
                )
            ).all()
        )
        by_id = {c.id: c for c in crews}
        live = (
            await db.scalars(
                select(DavyFight)
                .where(
                    DavyFight.guild_id == guild_id,
                    DavyFight.state.in_([FightState.PENDING, FightState.PREPARING]),
                )
                .order_by(DavyFight.created_at.desc())
                .limit(10)
            )
        ).all()
        recent = (
            await db.scalars(
                select(DavyFight)
                .where(DavyFight.guild_id == guild_id, DavyFight.state == FightState.COMPLETE)
                .order_by(DavyFight.completed_at.desc())
                .limit(6)
            )
        ).all()

    def side(crew_id: int) -> dict:
        crew = by_id.get(crew_id)
        return {"name": crew.name if crew else "Lost at sea", "color": crew.color if crew else "#64748b"}

    def fight_card(f: DavyFight) -> dict:
        sailors = list((f.rally or {}).get("sailors", {}).values())
        return {
            "id": f.id,
            "challenger": side(f.challenger_id),
            "defender": side(f.defender_id),
            "stake": f.stake,
            "state": f.state,
            "mandatory": f.mandatory,
            "equalized_size": f.equalized_size,
            "rallied": [sailors.count(f.challenger_id), sailors.count(f.defender_id)],
            "prepare_until": f.prepare_until,
            "expires_at": f.created_at + timedelta(hours=settings().challenge_expiry_hours),
        }

    return {
        "disclaimer": DISCLAIMER,
        "crews": [_crew_card(c, rosters.get(c.id, 0)) for c in crews[:12]],
        "crew_count": len(crews),
        "live_fights": [fight_card(f) for f in live],
        "recent_fights": [
            {
                **fight_card(f),
                "winner": side(f.winner_id),
                "completed_at": f.completed_at,
                "rounds": [
                    {"game": GAMES[r["game"]], "winner": side(r["winner_id"])["name"]}
                    for r in f.rounds or []
                ],
            }
            for f in recent
        ],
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
