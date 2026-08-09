from __future__ import annotations

from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from math import floor

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import (
    Alliance,
    AllianceMember,
    Article,
    Bounty,
    CanonCharacter,
    CanonCrew,
    CharacterAssignment,
    CountryAffiliation,
    CountryInfluence,
    CrewLevel,
    CrewMember,
    CrewRating,
    CrewState,
    DavyFight,
    FightState,
    GovernmentAction,
    ServerCrew,
    Spoiler,
    TerritoryHistory,
)

LEVELS = {
    CrewLevel.ROOKIE: (6, 4),
    CrewLevel.GRAND_LINE: (8, 5),
    CrewLevel.SUPERNOVA: (10, 7),
    CrewLevel.EMPEROR: (12, 8),
}


class RuleError(ValueError):
    pass


async def canon_crews(db: AsyncSession, guild_id: int, manga: bool = False):
    q = select(CanonCrew).where(CanonCrew.spoiler_level != Spoiler.RESTRICTED)
    q = q.where(CanonCrew.continuity == "canon")
    if not manga:
        q = q.where(CanonCrew.spoiler_level == Spoiler.ANIME)
    crews = (await db.scalars(q.order_by(CanonCrew.official_name))).all()
    claims = set(
        (
            await db.scalars(
                select(ServerCrew.canon_crew_id).where(
                    ServerCrew.guild_id == guild_id, ServerCrew.canon_crew_id.is_not(None)
                )
            )
        ).all()
    )
    return [(c, "claimed" if c.id in claims else "available") for c in crews]


async def claim_crew(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    display_name: str,
    canon_id: int,
    level: CrewLevel = CrewLevel.ROOKIE,
):
    if await db.scalar(
        select(ServerCrew.id).where(
            ServerCrew.guild_id == guild_id, ServerCrew.canon_crew_id == canon_id
        )
    ):
        raise RuleError("That canonical crew is already claimed.")
    if await db.scalar(
        select(ServerCrew.id).where(
            ServerCrew.guild_id == guild_id, ServerCrew.captain_user_id == user_id
        )
    ):
        raise RuleError("You already captain a crew.")
    canon = await db.get(CanonCrew, canon_id)
    if not canon:
        raise RuleError("Unknown canonical crew.")
    capacity, minimum = LEVELS[level]
    now = datetime.now(UTC)
    crew = ServerCrew(
        guild_id=guild_id,
        name=canon.official_name,
        canon_crew_id=canon.id,
        captain_user_id=user_id,
        captain_name=display_name,
        jolly_roger_url=canon.jolly_roger_url,
        level=level,
        capacity=capacity,
        minimum_roster=minimum,
        provisional_until=now + timedelta(days=7),
    )
    db.add(crew)
    await db.flush()
    db.add(
        CrewMember(guild_id=guild_id, crew_id=crew.id, user_id=user_id, display_name=display_name)
    )
    captain = await db.scalar(
        select(CanonCharacter).where(
            CanonCharacter.crew_id == canon.id,
            func.lower(CanonCharacter.name) == func.lower(canon.captain_name or ""),
        )
    )
    if captain:
        db.add(
            CharacterAssignment(
                guild_id=guild_id,
                crew_id=crew.id,
                user_id=user_id,
                character_id=captain.id,
                position=captain.role,
            )
        )
    await db.commit()
    return crew


async def create_custom_crew(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    display_name: str,
    name: str,
    captain_name: str,
    description: str,
    color: str,
    values: list[str],
    capacity: int,
):
    existing = (
        await db.scalars(select(ServerCrew.name).where(ServerCrew.guild_id == guild_id))
    ).all()
    canon = (await db.scalars(select(CanonCrew.official_name))).all()
    normalized = name.casefold().strip()
    if any(
        SequenceMatcher(None, normalized, x.casefold()).ratio() >= 0.82 for x in [*existing, *canon]
    ):
        raise RuleError("That name too closely imitates an existing or canonical crew.")
    if capacity < 4 or capacity > 12:
        raise RuleError("Roster size must be between 4 and 12.")
    now = datetime.now(UTC)
    minimum = max(3, round(capacity * 0.65))
    crew = ServerCrew(
        guild_id=guild_id,
        name=name,
        canon_crew_id=None,
        captain_user_id=user_id,
        captain_name=captain_name,
        description=description,
        color=color,
        values=values,
        capacity=capacity,
        minimum_roster=minimum,
        provisional_until=now + timedelta(days=7),
    )
    db.add(crew)
    await db.flush()
    db.add(
        CrewMember(guild_id=guild_id, crew_id=crew.id, user_id=user_id, display_name=display_name)
    )
    db.add(
        CharacterAssignment(
            guild_id=guild_id,
            crew_id=crew.id,
            user_id=user_id,
            original_name=captain_name,
            position="Captain",
        )
    )
    await db.commit()
    return crew


async def select_character(db: AsyncSession, guild_id: int, user_id: int, character_id: int):
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id, CrewMember.user_id == user_id, CrewMember.active
        )
    )
    if not member:
        raise RuleError("Join a crew first.")
    crew = await db.get(ServerCrew, member.crew_id)
    char = await db.get(CanonCharacter, character_id)
    if not char or not char.selectable or crew.canon_crew_id != char.crew_id:
        raise RuleError("That character is not an open slot in your crew.")
    if (
        char.senior
        and member.contribution_score < char.minimum_contribution
        and crew.captain_user_id != user_id
    ):
        raise RuleError(
            f"This senior role requires {char.minimum_contribution} contribution points."
        )
    previous = await db.scalar(
        select(CharacterAssignment).where(
            CharacterAssignment.guild_id == guild_id,
            CharacterAssignment.user_id == user_id,
            CharacterAssignment.released_at.is_(None),
        )
    )
    if previous:
        if datetime.now(UTC) - previous.assigned_at < timedelta(
            days=settings().character_cooldown_days
        ):
            raise RuleError("Your character-change cooldown is still active.")
        previous.released_at = datetime.now(UTC)
        await db.flush()
    if await db.scalar(
        select(CharacterAssignment.id).where(
            CharacterAssignment.guild_id == guild_id,
            CharacterAssignment.character_id == character_id,
            CharacterAssignment.released_at.is_(None),
        )
    ):
        raise RuleError("That character is already claimed.")
    assignment = CharacterAssignment(
        guild_id=guild_id,
        crew_id=crew.id,
        user_id=user_id,
        character_id=char.id,
        position=char.role,
    )
    db.add(assignment)
    await db.commit()
    return assignment


def role_suggestions(interests: list[str], contribution: int) -> list[str]:
    mapping = {
        "helpful": "Doctor / Support",
        "organiser": "Navigator / Officer",
        "creative": "Musician / Artist",
        "competitive": "Combatant",
        "research": "Archaeologist / Intelligence",
    }
    suggestions = [v for k, v in mapping.items() if any(k in x.casefold() for x in interests)] or [
        "Crew Member"
    ]
    if contribution < 50:
        suggestions = [x.replace(" / Officer", "") for x in suggestions]
    return suggestions


def calculate_rating(seasonal: float, event: float, roster: float, matches: float) -> float:
    return round(0.40 * seasonal + 0.25 * event + 0.20 * roster + 0.15 * matches, 2)


def rating_tier(value: float) -> str:
    return (
        "emperor"
        if value >= 850
        else "new_world"
        if value >= 650
        else "grand_line"
        if value >= 400
        else "rookie"
    )


async def challenge(
    db: AsyncSession,
    guild_id: int,
    challenger_id: int,
    defender_id: int,
    kind: str = "standard",
    reward: str = "recognition",
):
    a, b = await db.get(ServerCrew, challenger_id), await db.get(ServerCrew, defender_id)
    if not a or not b or a.guild_id != guild_id or b.guild_id != guild_id or a.id == b.id:
        raise RuleError("Invalid crews.")
    now = datetime.now(UTC)
    if any(x and x > now for x in [a.protected_until, b.protected_until]):
        raise RuleError("A crew is under protection.")
    shared_alliance = await db.scalar(
        select(Alliance.id)
        .join(AllianceMember)
        .where(
            Alliance.guild_id == guild_id,
            Alliance.status == "active",
            AllianceMember.crew_id == a.id,
            Alliance.id.in_(
                select(AllianceMember.alliance_id).where(
                    AllianceMember.crew_id == b.id,
                    AllianceMember.left_at.is_(None),
                )
            ),
        )
    )
    if shared_alliance:
        raise RuleError("Officially allied crews cannot challenge each other.")
    ra = await db.scalar(select(CrewRating).where(CrewRating.crew_id == a.id))
    rb = await db.scalar(select(CrewRating).where(CrewRating.crew_id == b.id))
    if (
        not ra
        or not rb
        or ra.tier != rb.tier
        or abs(ra.rating - rb.rating) > max(ra.rating, rb.rating, 1) * 0.15
    ):
        raise RuleError("Crews must share a tier and be within 15% rating.")
    ac = await db.scalar(
        select(func.count())
        .select_from(CrewMember)
        .where(CrewMember.crew_id == a.id, CrewMember.active)
    )
    bc = await db.scalar(
        select(func.count())
        .select_from(CrewMember)
        .where(CrewMember.crew_id == b.id, CrewMember.active)
    )
    if abs(ac - bc) > 2:
        raise RuleError("Active line-ups differ by more than two.")
    recent = await db.scalar(
        select(DavyFight.id).where(
            or_(DavyFight.challenger_id == a.id, DavyFight.defender_id == a.id),
            or_(DavyFight.challenger_id == b.id, DavyFight.defender_id == b.id),
            DavyFight.created_at > now - timedelta(days=30),
        )
    )
    if recent:
        raise RuleError("These crews fought within the last 30 days.")
    mandatory = b.state == CrewState.VULNERABLE
    if mandatory and await db.scalar(
        select(DavyFight.id).where(
            DavyFight.defender_id == b.id,
            DavyFight.mandatory,
            DavyFight.created_at > now - timedelta(days=14),
            DavyFight.state != FightState.REJECTED,
        )
    ):
        raise RuleError("This crew has already met its mandatory defence limit.")
    challenger_deposit = floor(a.weekly_bp * 0.05)
    defender_deposit = floor(b.weekly_bp * 0.03)
    a.weekly_bp -= challenger_deposit
    b.weekly_bp -= defender_deposit
    fight = DavyFight(
        guild_id=guild_id,
        challenger_id=a.id,
        defender_id=b.id,
        kind=kind,
        reward=reward,
        mandatory=mandatory,
        state=FightState.PREPARING if mandatory else FightState.PENDING,
        challenger_deposit=challenger_deposit,
        defender_deposit=defender_deposit,
        equalized_size=min(ac, bc),
        prepare_until=now + timedelta(hours=48) if mandatory else None,
    )
    db.add(fight)
    await db.commit()
    return fight


async def accept_fight(db: AsyncSession, guild_id: int, fight_id: int, captain_id: int):
    fight = await db.get(DavyFight, fight_id)
    defender = await db.get(ServerCrew, fight.defender_id) if fight else None
    if (
        not fight
        or fight.guild_id != guild_id
        or not defender
        or defender.captain_user_id != captain_id
    ):
        raise RuleError("Only the defending captain can accept this fight.")
    if fight.state != FightState.PENDING:
        raise RuleError("This fight is not awaiting acceptance.")
    fight.state = FightState.PREPARING
    fight.prepare_until = datetime.now(UTC) + timedelta(hours=48)
    await db.commit()
    return fight


async def complete_fight(db: AsyncSession, guild_id: int, fight_id: int, winner_id: int):
    fight = await db.get(DavyFight, fight_id)
    if (
        not fight
        or fight.guild_id != guild_id
        or fight.state not in [FightState.PREPARING, FightState.ACTIVE, FightState.REVIEW]
    ):
        raise RuleError("Fight cannot be completed from its current state.")
    if winner_id not in [fight.challenger_id, fight.defender_id]:
        raise RuleError("Winner did not participate in this fight.")
    winner = await db.get(ServerCrew, winner_id)
    loser = await db.get(
        ServerCrew, fight.defender_id if winner_id == fight.challenger_id else fight.challenger_id
    )
    winner.weekly_bp += (
        fight.challenger_deposit if winner.id == fight.challenger_id else fight.defender_deposit
    )
    fight.winner_id = winner.id
    fight.state = FightState.COMPLETE
    fight.completed_at = datetime.now(UTC)
    loser.protected_until = datetime.now(UTC) + timedelta(days=7)
    loser.state = CrewState.RECOVERY
    headline = f"{winner.name.upper()} WIN DAVY BACK FIGHT #{fight.id}!"
    body = f"{winner.name} defeated {loser.name}. The defeated deposit was destroyed; the winner received no automatic BP award. Reward: {fight.reward.replace('_', ' ')}."
    db.add(
        Article(
            guild_id=guild_id,
            slug=f"davy-{fight.id}-{int(datetime.now(UTC).timestamp())}",
            headline=headline,
            body=body,
            category="davy_back",
            crew_id=winner.id,
            published=False,
        )
    )
    await db.commit()
    return fight


async def weekly_maintenance(db: AsyncSession, guild_id: int):
    now = datetime.now(UTC)
    changed = []
    for crew in (
        await db.scalars(
            select(ServerCrew).where(
                ServerCrew.guild_id == guild_id,
                ServerCrew.state.not_in([CrewState.DISBANDED, CrewState.RECOVERY]),
            )
        )
    ).all():
        count = await db.scalar(
            select(func.count())
            .select_from(CrewMember)
            .where(CrewMember.crew_id == crew.id, CrewMember.active)
        )
        unsafe = count < crew.minimum_roster
        inactive = crew.last_active_at < now - timedelta(days=14)
        provisional_failed = (
            crew.state == CrewState.PROVISIONAL and crew.provisional_until <= now and unsafe
        )
        if unsafe and crew.vulnerable_since is None:
            crew.vulnerable_since = now
        if (
            provisional_failed
            or (unsafe and crew.vulnerable_since <= now - timedelta(days=7))
            or inactive
        ):
            crew.state = CrewState.VULNERABLE
            changed.append(crew.id)
        elif not unsafe and crew.state in [CrewState.PROVISIONAL, CrewState.VULNERABLE]:
            crew.state = CrewState.ACTIVE
            crew.vulnerable_since = None
    inactive_members = (
        await db.scalars(
            select(CrewMember).where(
                CrewMember.guild_id == guild_id,
                CrewMember.active,
                CrewMember.last_active_at < now - timedelta(days=30),
            )
        )
    ).all()
    for member in inactive_members:
        member.active = False
        assignment = await db.scalar(
            select(CharacterAssignment).where(
                CharacterAssignment.guild_id == guild_id,
                CharacterAssignment.user_id == member.user_id,
                CharacterAssignment.released_at.is_(None),
            )
        )
        if assignment:
            assignment.released_at = now
    await db.commit()
    return changed


async def affiliate_country(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    country_code: str,
    season: str,
    public: bool = False,
):
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id, CrewMember.user_id == user_id, CrewMember.active
        )
    )
    if not member:
        raise RuleError("Join an active crew first.")
    existing = await db.scalar(
        select(CountryAffiliation).where(
            CountryAffiliation.guild_id == guild_id,
            CountryAffiliation.season == season,
            CountryAffiliation.user_id == user_id,
        )
    )
    if existing:
        raise RuleError(
            "You already selected a country this season; changes require staff review after the cooldown."
        )
    row = CountryAffiliation(
        guild_id=guild_id,
        season=season,
        user_id=user_id,
        crew_id=member.crew_id,
        country_code=country_code.upper(),
        public_consent=public,
    )
    db.add(row)
    await db.commit()
    return row


def influence_score(work: float, contrib: float, events: float, community: float) -> float:
    return round(work * 0.50 + contrib * 0.25 + events * 0.15 + community * 0.10, 2)


async def resolve_territories(db: AsyncSession, guild_id: int, season: str):
    rows = (
        await db.scalars(
            select(CountryInfluence).where(
                CountryInfluence.guild_id == guild_id, CountryInfluence.season == season
            )
        )
    ).all()
    grouped = {}
    for row in rows:
        row.score = influence_score(row.verified_work, row.contributions, row.events, row.community)
        grouped.setdefault(row.country_code, []).append(row)
    results = []
    for code, contenders in grouped.items():
        eligible = []
        for row in contenders:
            reps = await db.scalar(
                select(func.count())
                .select_from(CountryAffiliation)
                .where(
                    CountryAffiliation.guild_id == guild_id,
                    CountryAffiliation.season == season,
                    CountryAffiliation.country_code == code,
                    CountryAffiliation.crew_id == row.crew_id,
                )
            )
            if reps:
                eligible.append(row)
        eligible.sort(key=lambda x: x.score, reverse=True)
        lead = eligible[0] if eligible else None
        previous = await db.scalar(
            select(TerritoryHistory)
            .where(
                TerritoryHistory.guild_id == guild_id,
                TerritoryHistory.season == season,
                TerritoryHistory.country_code == code,
            )
            .order_by(TerritoryHistory.changed_at.desc())
        )
        if not lead or lead.score < settings().territory_threshold:
            state, owner = "world_government", None
        elif len(eligible) > 1 and eligible[1].score >= lead.score * 0.9:
            shared = await db.scalar(
                select(Alliance.id)
                .join(AllianceMember)
                .where(
                    Alliance.guild_id == guild_id,
                    Alliance.status == "active",
                    AllianceMember.crew_id == lead.crew_id,
                    Alliance.id.in_(
                        select(AllianceMember.alliance_id).where(
                            AllianceMember.crew_id == eligible[1].crew_id
                        )
                    ),
                )
            )
            state, owner = ("alliance_sphere", lead.crew_id) if shared else ("contested", None)
        else:
            state, owner = "pirate_territory", lead.crew_id
        db.add(
            TerritoryHistory(
                guild_id=guild_id,
                season=season,
                country_code=code,
                state=state,
                crew_id=owner,
                score=lead.score if lead else 0,
            )
        )
        results.append((code, state, owner))
        if owner and (not previous or previous.crew_id != owner or previous.state != state):
            crew = await db.get(ServerCrew, owner)
            db.add(
                Article(
                    guild_id=guild_id,
                    slug=f"territory-{code.lower()}-{int(datetime.now(UTC).timestamp())}",
                    headline=f"BIG NEWS! {crew.name.upper()} CLAIM {code}!",
                    body=f"After verified projects, contributions and events, {crew.name} reached {lead.score:.1f} Country Influence in {code}. This is a fictional server-game territory, not a political claim.",
                    category="territory",
                    crew_id=owner,
                    country_code=code,
                    published=False,
                )
            )
    await db.commit()
    return results


async def issue_bounty(
    db: AsyncSession, guild_id: int, user_id: int, amount: int, reason: str, issuer: int
):
    if amount < 0:
        raise RuleError("Bounties cannot be negative.")
    for old in (
        await db.scalars(
            select(Bounty).where(
                Bounty.guild_id == guild_id, Bounty.user_id == user_id, Bounty.active
            )
        )
    ).all():
        old.active = False
    row = Bounty(guild_id=guild_id, user_id=user_id, amount=amount, reason=reason, issued_by=issuer)
    db.add(row)
    await db.commit()
    return row


async def declare_emergency(
    db: AsyncSession, guild_id: int, target: int, reason: str, issuer: int, hours: int = 72
):
    if hours < 24 or hours > 168:
        raise RuleError("Emergencies must last 24–168 hours.")
    row = GovernmentAction(
        guild_id=guild_id,
        kind="grand_line_emergency",
        target_crew_id=target,
        reason=reason,
        issued_by=issuer,
        ends_at=datetime.now(UTC) + timedelta(hours=hours),
        fair_terms={"equalized_teams": True, "one_defence_per_14_days": True, "staff_review": True},
    )
    db.add(row)
    crew = await db.get(ServerCrew, target)
    crew.state = CrewState.VULNERABLE
    crew.vulnerable_since = datetime.now(UTC)
    await db.commit()
    return row
