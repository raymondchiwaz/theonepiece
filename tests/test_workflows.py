from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from one_piece_world.models import (
    Base,
    CanonCharacter,
    CanonCrew,
    CrewMember,
    ServerCrew,
)
from one_piece_world.services import (
    RuleError,
    accept_fight,
    challenge,
    claim_crew,
    complete_fight,
    join_crew,
    leave_crew,
    poach_member,
    resolve_territories,
    select_character,
    set_influence,
)


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def canon(db):
    crew = CanonCrew(
        slug="heart-test",
        official_name="Heart Test Pirates",
        captain_name="Law Test",
        canon_source="test",
        verified_on=datetime.now(UTC).date(),
    )
    db.add(crew)
    await db.flush()
    captain = CanonCharacter(crew_id=crew.id, name="Law Test", role="Captain")
    navigator = CanonCharacter(crew_id=crew.id, name="Bepo Test", role="Navigator")
    db.add_all([captain, navigator])
    await db.commit()
    return crew, captain, navigator


async def make_crew(db, name, captain_id, weekly_bp=1000):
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
    for index in range(4):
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


async def test_claim_and_character_uniqueness(db):
    crew, _, navigator = await canon(db)
    server = await claim_crew(db, 1, 10, "Captain", crew.id)
    db.add(CrewMember(guild_id=1, crew_id=server.id, user_id=11, display_name="Member"))
    await db.commit()
    await select_character(db, 1, 11, navigator.id)
    db.add(CrewMember(guild_id=1, crew_id=server.id, user_id=12, display_name="Other"))
    await db.commit()
    with pytest.raises(RuleError, match="already claimed"):
        await select_character(db, 1, 12, navigator.id)
    with pytest.raises(RuleError, match="already claimed"):
        await claim_crew(db, 1, 99, "Other Captain", crew.id)


async def test_berries_fight_pot_goes_to_winner(db):
    a = await make_crew(db, "A", 1)
    b = await make_crew(db, "B", 2)
    fight = await challenge(db, 1, a.id, b.id, stake="berries")
    assert (a.weekly_bp, b.weekly_bp) == (950, 950)
    assert not fight.mandatory
    await accept_fight(db, 1, fight.id, 2)
    await complete_fight(db, 1, fight.id, a.id)
    assert (a.weekly_bp, a.wins) == (1050, 1)
    assert (b.weekly_bp, b.losses) == (950, 1)
    assert b.state == "recovery" and b.protected_until is not None


async def test_broke_crew_cannot_stake_berries(db):
    a = await make_crew(db, "Rich", 1, weekly_bp=100)
    b = await make_crew(db, "Poor", 2, weekly_bp=10)
    with pytest.raises(RuleError, match="can't cover"):
        await challenge(db, 1, a.id, b.id, stake="berries")


async def test_vulnerable_crew_fights_mandatorily_once(db):
    a = await make_crew(db, "A", 1)
    b = await make_crew(db, "B", 2)
    b.state = "vulnerable"
    await db.commit()
    fight = await challenge(db, 1, a.id, b.id, stake="bragging_rights")
    assert fight.mandatory and fight.pot == 0
    await complete_fight(db, 1, fight.id, a.id)
    b.protected_until = None
    b.state = "vulnerable"
    await db.commit()
    with pytest.raises(RuleError, match="fortnight"):
        await challenge(db, 1, a.id, b.id, stake="bragging_rights")


async def test_poach_after_crew_member_stake(db):
    a = await make_crew(db, "A", 1)
    b = await make_crew(db, "B", 2)
    await join_crew(db, 1, 999, "Sailor", "B")
    fight = await challenge(db, 1, a.id, b.id, stake="crew_member")
    await accept_fight(db, 1, fight.id, 2)
    await complete_fight(db, 1, fight.id, a.id)
    stolen, victim, done = await poach_member(db, 1, 1, 999)
    assert stolen.user_id == 999 and victim.id == b.id and done.id == fight.id
    assert stolen.crew_id == a.id
    with pytest.raises(RuleError, match="No fresh victory"):
        await poach_member(db, 1, 1, 998)


async def test_poach_protects_captains_and_strangers(db):
    a = await make_crew(db, "A", 1)
    b = await make_crew(db, "B", 2)
    fight = await challenge(db, 1, a.id, b.id, stake="crew_member")
    await accept_fight(db, 1, fight.id, 2)
    await complete_fight(db, 1, fight.id, a.id)
    with pytest.raises(RuleError, match="oath binds"):
        await poach_member(db, 1, 1, 2)
    with pytest.raises(RuleError, match="doesn't serve"):
        await poach_member(db, 1, 1, 555)


async def test_leave_and_join_flow(db):
    a = await make_crew(db, "A", 1)
    await join_crew(db, 1, 77, "Newbie", "A")
    name = await leave_crew(db, 1, 77)
    assert name == "A"
    with pytest.raises(RuleError, match="don't belong"):
        await leave_crew(db, 1, 77)
    assert a.name == "A"


async def test_territory_requires_representative(db):
    crew = await make_crew(db, "Map Crew", 1)
    await set_influence(db, 1, crew.id, "ZW", 250)
    assert (await resolve_territories(db, 1))[0][1] == "world_government"
    from one_piece_world.models import CountryAffiliation

    db.add(
        CountryAffiliation(guild_id=1, user_id=5, crew_id=crew.id, country_code="ZW")
    )
    await db.commit()
    assert (await resolve_territories(db, 1))[0][1] == "pirate_territory"
