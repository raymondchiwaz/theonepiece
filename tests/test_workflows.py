from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from one_piece_world.models import (
    Base,
    CanonCharacter,
    CanonCrew,
    CountryAffiliation,
    CountryInfluence,
    CrewMember,
    CrewRating,
    ServerCrew,
)
from one_piece_world.services import (
    RuleError,
    accept_fight,
    challenge,
    claim_crew,
    complete_fight,
    resolve_territories,
    select_character,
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


async def test_fight_deposits_and_recovery(db):
    deadline = datetime.now(UTC) + timedelta(days=7)
    a = ServerCrew(
        guild_id=1,
        name="A",
        captain_user_id=1,
        captain_name="A",
        weekly_bp=1000,
        provisional_until=deadline,
    )
    b = ServerCrew(
        guild_id=1,
        name="B",
        captain_user_id=2,
        captain_name="B",
        weekly_bp=1000,
        provisional_until=deadline,
    )
    db.add_all([a, b])
    await db.flush()
    for index in range(4):
        db.add(CrewMember(guild_id=1, crew_id=a.id, user_id=100 + index, display_name="A"))
        db.add(CrewMember(guild_id=1, crew_id=b.id, user_id=200 + index, display_name="B"))
    db.add_all(
        [
            CrewRating(crew_id=a.id, rating=500, tier="grand_line"),
            CrewRating(crew_id=b.id, rating=525, tier="grand_line"),
        ]
    )
    await db.commit()
    fight = await challenge(db, 1, a.id, b.id)
    assert (a.weekly_bp, b.weekly_bp) == (950, 970)
    await accept_fight(db, 1, fight.id, 2)
    await complete_fight(db, 1, fight.id, a.id)
    assert a.weekly_bp == 1000
    assert b.weekly_bp == 970 and b.protected_until is not None


async def test_territory_requires_representative(db):
    deadline = datetime.now(UTC) + timedelta(days=7)
    crew = ServerCrew(
        guild_id=1, name="Map Crew", captain_user_id=1, captain_name="A", provisional_until=deadline
    )
    db.add(crew)
    await db.flush()
    db.add(
        CountryInfluence(
            guild_id=1, season="S1", country_code="ZW", crew_id=crew.id, verified_work=250
        )
    )
    await db.commit()
    assert (await resolve_territories(db, 1, "S1"))[0][1] == "world_government"
    db.add(
        CountryAffiliation(guild_id=1, season="S1", user_id=1, crew_id=crew.id, country_code="ZW")
    )
    await db.commit()
    assert (await resolve_territories(db, 1, "S1"))[0][1] == "pirate_territory"
