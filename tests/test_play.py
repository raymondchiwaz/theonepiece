import random
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from one_piece_world.models import (
    Article,
    Base,
    Bounty,
    CountryAffiliation,
    CountryInfluence,
    CrewMember,
    ServerCrew,
)
from one_piece_world.services import (
    RuleError,
    accept_fight,
    challenge,
    complete_fight,
    create_custom_crew,
    expire_stale_challenges,
    join_crew,
    keep_pledges,
    leave_crew,
    rally,
    resolve_due_fights,
    sail,
    take_pledge,
)
from one_piece_world.voyage import play_rounds, roll_voyage, title


@pytest.fixture
async def factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def db(factory):
    async with factory() as session:
        yield session


async def make_crew(db, name, captain_id, weekly_bp=0, size=4):
    crew = ServerCrew(
        guild_id=1,
        name=name,
        captain_user_id=captain_id,
        captain_name=name,
        weekly_bp=weekly_bp,
        provisional_until=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(crew)
    await db.flush()
    db.add(CrewMember(guild_id=1, crew_id=crew.id, user_id=captain_id, display_name=f"{name}-cap"))
    for index in range(1, size):
        db.add(
            CrewMember(
                guild_id=1,
                crew_id=crew.id,
                user_id=captain_id * 1000 + index,
                display_name=f"{name}-{index}",
            )
        )
    await db.commit()
    return crew


def test_voyage_courses_trade_safety_for_size():
    east = [roll_voyage("east_blue", "Nami", rng=random.Random(n)) for n in range(200)]
    new = [roll_voyage("new_world", "Nami", rng=random.Random(n)) for n in range(200)]
    assert all(v.success for v in east)
    assert 0.25 < sum(v.success for v in new) / 200 < 0.6
    assert max(v.chest for v in new) > max(v.chest for v in east)
    assert "Nami" in east[0].story


def test_streak_boosts_haul_and_titles_climb():
    base = roll_voyage("east_blue", "Usopp", 1, random.Random(3))
    hot = roll_voyage("east_blue", "Usopp", 6, random.Random(3))
    assert hot.chest == round(base.chest / base.multiplier * 1.5)
    assert title(1000) == "Cabin Boy" and title(150_000_000) == "Supernova"


def test_rallied_power_tilts_rounds():
    power = {"1": {"donut": 6, "groggy": 6, "combat": 6}}
    wins = sum(play_rounds(power, 1, 2, random.Random(n))[0] == 1 for n in range(300))
    assert wins > 270
    _, rounds = play_rounds({}, 1, 2, random.Random(0))
    assert 2 <= len(rounds) <= 3


async def test_sail_fills_chest_bounty_and_influence(factory):
    async with factory() as db:
        crew = await make_crew(db, "Straw Hat Test", 1)
        db.add(CountryAffiliation(guild_id=1, user_id=1, crew_id=crew.id, country_code="ZW"))
        await db.commit()
        report = await sail(db, 1, 1, "east_blue", rng=random.Random(1))
    assert report.voyage.success and report.crew.weekly_bp == report.voyage.chest > 0
    assert report.bounty == report.voyage.bounty and report.streak == 1
    async with factory() as db:  # fresh session: datetimes come back from SQLite
        influence = await db.scalar(select(CountryInfluence.influence))
        assert influence == 5
        with pytest.raises(RuleError, match="docked"):
            await sail(db, 1, 1, "east_blue")
        member = await db.scalar(select(CrewMember).where(CrewMember.user_id == 1))
        member.last_sailed_at = datetime.now(UTC) - timedelta(hours=30)
        await db.commit()
        again = await sail(db, 1, 1, "east_blue", rng=random.Random(2))
    assert again.streak == 2


async def test_rally_then_clock_plays_the_fight(factory):
    async with factory() as db:
        a = await make_crew(db, "A", 1, size=2)
        b = await make_crew(db, "B", 2, size=3)
        fight = await challenge(db, 1, a.id, b.id, stake="bragging_rights", channel_id=55)
        with pytest.raises(RuleError, match="no fight in preparation"):
            await rally(db, 1, 1, "donut")
        await accept_fight(db, 1, fight.id, 2)
        await rally(db, 1, 1, "combat")
        await rally(db, 1, 1001, "combat")
        with pytest.raises(RuleError, match="already rallied"):
            await rally(db, 1, 1, "donut")
        await rally(db, 1, 2, "donut")
        await rally(db, 1, 2001, "donut")
        with pytest.raises(RuleError, match="Fair terms"):
            await rally(db, 1, 2002, "groggy")
    async with factory() as db:
        assert await resolve_due_fights(db) == []
        played = await resolve_due_fights(db, random.Random(4), datetime.now(UTC) + timedelta(days=2))
        (done, winner, loser), = played
        assert done.state == "complete" and done.rounds and done.channel_id == 55
        assert done.rally["power"][str(a.id)]["combat"] == 3  # captain counts double in combat
        posters = {x.user_id: x.amount for x in (await db.scalars(select(Bounty))).all()}
        assert posters[winner.captain_user_id] == 20_000_000
        assert posters[loser.captain_user_id] == 5_000_000
        assert (await db.scalar(select(Article).where(Article.category == "davy_back"))).published


async def test_ignored_berry_challenge_lapses_and_refunds(db):
    a = await make_crew(db, "A", 1, weekly_bp=100)
    b = await make_crew(db, "B", 2, weekly_bp=100)
    fight = await challenge(db, 1, a.id, b.id, stake="berries")
    assert (a.weekly_bp, b.weekly_bp) == (50, 50)
    assert await expire_stale_challenges(db) == []
    fight.created_at = datetime.now(UTC) - timedelta(days=3)
    await db.commit()
    assert [f.id for f in await expire_stale_challenges(db)] == [fight.id]
    assert (a.weekly_bp, b.weekly_bp, fight.state) == (100, 100, "expired")
    await challenge(db, 1, a.id, b.id, stake="bragging_rights")  # no longer locked out


async def test_wins_promote_the_crew(db):
    a = await make_crew(db, "A", 1)
    b = await make_crew(db, "B", 2)
    a.wins = 2
    await db.commit()
    fight = await challenge(db, 1, a.id, b.id, stake="bragging_rights")
    await accept_fight(db, 1, fight.id, 2)
    await complete_fight(db, 1, fight.id, a.id)
    assert (a.level, a.capacity) == ("grand_line", 8)


async def test_sailor_can_rejoin_after_leaving(db):
    await make_crew(db, "A", 1)
    await make_crew(db, "B", 2)
    await join_crew(db, 1, 77, "Drifter", "A")
    await leave_crew(db, 1, 77)
    row = await join_crew(db, 1, 77, "Drifter", "B")
    assert row.name == "B"


async def test_custom_crew_names_are_checked_for_imitation(db):
    await make_crew(db, "Red Hair Pirates", 1)
    with pytest.raises(RuleError, match="imitates"):
        await create_custom_crew(db, 1, 9, "x", "Red Hare Pirates", "Cap", "", 6)
    crew = await create_custom_crew(db, 1, 9, "x", "Moonlit Tide", "Cap", "Night sailors.", 6)
    assert crew.minimum_roster == 4


async def test_pledges_reward_daily_and_stay_private(factory):
    async with factory() as db:
        await make_crew(db, "A", 1)
        await take_pledge(db, 1, 1, "Example Corp", public=True)
        await take_pledge(db, 1, 1, "  Another   @Thing ")
        with pytest.raises(RuleError, match="already carry"):
            await take_pledge(db, 1, 1, "example corp")
        report = await keep_pledges(db, 1, 1, "Robin")
    assert (report.kept, report.best_streak, report.bounty) == (2, 1, 2_000_000)
    async with factory() as db:
        with pytest.raises(RuleError, match="already renewed"):
            await keep_pledges(db, 1, 1, "Robin")
        stories = " ".join(a.headline + a.body for a in (await db.scalars(select(Article))).all())
        poster = await db.scalar(select(Bounty))
    assert "Example" not in stories and "Example" not in poster.reason
