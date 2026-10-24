import random
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from one_piece_world import api
from one_piece_world.models import Base, CrewMember, ServerCrew
from one_piece_world.services import (
    accept_fight,
    challenge,
    rally,
    resolve_due_fights,
    take_pledge,
)


@pytest.fixture
async def client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(api, "Session", factory)
    async with factory() as db:
        for n, name in ((1, "Sunny Test"), (2, "Merry Test"), (3, "Ark Test"), (4, "Moby Test")):
            crew = ServerCrew(
                guild_id=7,
                name=name,
                captain_user_id=n,
                captain_name=name,
                weekly_bp=n * 100,
                provisional_until=datetime.now(UTC),
            )
            db.add(crew)
            await db.flush()
            db.add(CrewMember(guild_id=7, crew_id=crew.id, user_id=n, display_name=f"cap{n}"))
        await db.commit()
        done = await challenge(db, 7, 1, 2, stake="bragging_rights")
        await accept_fight(db, 7, done.id, 2)
        await rally(db, 7, 1, "combat")
        await resolve_due_fights(db, random.Random(1), datetime.now(UTC) + timedelta(days=2))
        await challenge(db, 7, 3, 4, stake="berries")
        await take_pledge(db, 7, 1, "Secret Target Co")
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


async def test_world_shows_standings_and_arena_without_private_data(client):
    response = await client.get("/api/world", params={"guild_id": 7})
    assert response.status_code == 200
    data = response.json()
    assert data["crews"][0]["name"] == "Moby Test"  # richest chest leads
    assert data["crew_count"] == 4
    (live,) = data["live_fights"]
    assert live["state"] == "pending" and live["stake"] == "berries"
    (result,) = data["recent_fights"]
    assert result["winner"]["name"] in ("Sunny Test", "Merry Test")
    assert 2 <= len(result["rounds"]) <= 3
    text = response.text
    assert "Secret Target" not in text and "user_id" not in text and "sailors" not in text


async def test_bounties_carry_titles_and_flag_shortcut_is_gone(client, monkeypatch):
    posters = (await client.get("/api/bounties", params={"guild_id": 7})).json()["bounties"]
    assert posters[0]["title"] == "Pet (allegedly)"
    assert {p["title"] for p in posters[1:]} <= {"Cabin Boy", "Rookie"}
    assert (await client.post("/api/flags", json={})).status_code in (404, 405)
    snowflake = 1053658994675302491  # larger than JavaScript's MAX_SAFE_INTEGER
    monkeypatch.setattr(api, "settings", lambda: SimpleNamespace(discord_guild_id=snowflake))
    assert (await client.get("/api/config")).json() == {"default_guild_id": str(snowflake)}
