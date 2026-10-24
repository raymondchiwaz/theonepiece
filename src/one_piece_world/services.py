from __future__ import annotations

import random
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .flavor import CREW_COLORS
from .models import (
    Alliance,
    AllianceMember,
    Article,
    Bounty,
    BoycottPledge,
    CanonCharacter,
    CanonCrew,
    CharacterAssignment,
    CountryAffiliation,
    CountryInfluence,
    CrewLevel,
    CrewMember,
    CrewState,
    DavyFight,
    FightState,
    GovernmentAction,
    ServerCrew,
    Spoiler,
    TerritoryHistory,
)
from .voyage import COURSES, GAMES, MILLION, Voyage, play_rounds, roll_voyage, title

LEVELS = {
    CrewLevel.ROOKIE: (6, 3),
    CrewLevel.GRAND_LINE: (8, 4),
    CrewLevel.SUPERNOVA: (10, 5),
    CrewLevel.EMPEROR: (12, 6),
}

# Levels are earned by Davy Back wins, never picked.
PROMOTIONS = (
    (15, CrewLevel.EMPEROR),
    (8, CrewLevel.SUPERNOVA),
    (3, CrewLevel.GRAND_LINE),
)

STAKES = ("bragging_rights", "berries", "crew_member")

FIGHT_BOUNTY_WIN = 20 * MILLION
FIGHT_BOUNTY_BRAVE = 5 * MILLION
PLEDGE_BOUNTY = 2 * MILLION
PLEDGE_MILESTONES = (7, 30, 100)
MAX_PLEDGES = 5

WIN_HEADLINES = [
    "{w} SINK {l} IN DAVY BACK FIGHT #{n}!",
    "DAVY JONES APPROVES: {w} TAKE THE PRIZE FROM {l}!",
    "{w} HOIST THE FLAG OVER {l} — FIGHT #{n}!",
]

CLAIM_HEADLINES = ["{c} RAISES ITS FIRST FLAG!", "{c} SETS SAIL!", "BIG NEWS! {c} ENTERS THE GRAND LINE!"]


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
    db.add(
        _story(
            guild_id,
            f"crew-claim-{crew.id}",
            random.choice(CLAIM_HEADLINES).format(c=crew.name.upper()),
            f"Under captain {display_name}, a new flag joins the Grand Line.",
            "crew",
            crew_id=crew.id,
        )
    )
    await db.commit()
    return crew


def _story(guild_id, slug_base, headline, body, category, **kw) -> Article:
    """Game-generated stories print immediately; Morgans never sits on a scoop."""
    now = datetime.now(UTC)
    return Article(
        guild_id=guild_id,
        slug=f"{slug_base}-{int(now.timestamp())}-{secrets.token_hex(3)}",
        headline=headline,
        body=body,
        category=category,
        published=True,
        published_at=now,
        **kw,
    )


async def create_custom_crew(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    display_name: str,
    name: str,
    captain_name: str,
    description: str,
    capacity: int,
    emblem_url: str | None = None,
):
    existing = (
        await db.scalars(select(ServerCrew.name).where(ServerCrew.guild_id == guild_id))
    ).all()
    canon = (await db.scalars(select(CanonCrew.official_name))).all()
    normalized = name.casefold().strip()
    if any(
        SequenceMatcher(None, normalized, x.casefold()).ratio() >= 0.82
        for x in [*existing, *canon]
    ):
        raise RuleError("That name too closely imitates an existing or canonical crew.")
    if not 4 <= capacity <= 12:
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
        color=random.choice(CREW_COLORS),
        jolly_roger_url=emblem_url,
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
    db.add(
        _story(
            guild_id,
            f"crew-found-{crew.id}",
            random.choice(CLAIM_HEADLINES).format(c=crew.name.upper()),
            f"Captain {captain_name} hoists a brand-new flag. {description}".strip(),
            "crew",
            crew_id=crew.id,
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
        "helpful": "Doctor",
        "organiser": "Navigator",
        "creative": "Musician",
        "competitive": "Combatant",
        "research": "Archaeologist",
    }
    suggestions = [v for k, v in mapping.items() if any(k in x.casefold() for x in interests)] or [
        "All-Rounder"
    ]
    if contribution >= 50:
        suggestions = [f"Senior {x}" for x in suggestions]
    return suggestions


async def leave_crew(db: AsyncSession, guild_id: int, user_id: int) -> str:
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id, CrewMember.user_id == user_id, CrewMember.active
        )
    )
    if not member:
        raise RuleError("You don't belong to a crew.")
    crew = await db.get(ServerCrew, member.crew_id)
    if crew.captain_user_id == user_id:
        raise RuleError("Captains can't abandon ship. Disbanding comes later — ask staff for now.")
    member.active = False
    assignment = await db.scalar(
        select(CharacterAssignment).where(
            CharacterAssignment.guild_id == guild_id,
            CharacterAssignment.user_id == user_id,
            CharacterAssignment.released_at.is_(None),
        )
    )
    if assignment:
        assignment.released_at = datetime.now(UTC)
    await db.commit()
    return crew.name


async def roster_size(db: AsyncSession, crew_id: int) -> int:
    return await db.scalar(
        select(func.count())
        .select_from(CrewMember)
        .where(CrewMember.crew_id == crew_id, CrewMember.active)
    )


async def join_crew(db: AsyncSession, guild_id: int, user_id: int, display_name: str, crew_name: str):
    row = await db.scalar(
        select(ServerCrew).where(
            ServerCrew.guild_id == guild_id,
            func.lower(ServerCrew.name) == crew_name.casefold(),
        )
    )
    if not row:
        raise RuleError("Crew not found.")
    if await db.scalar(
        select(func.count())
        .select_from(CrewMember)
        .where(CrewMember.crew_id == row.id, CrewMember.active)
    ) >= row.capacity:
        raise RuleError("That ship is full!")
    existing = await db.scalar(
        select(CrewMember).where(CrewMember.guild_id == guild_id, CrewMember.user_id == user_id)
    )
    if existing and existing.active:
        raise RuleError("You already belong to a crew.")
    now = datetime.now(UTC)
    if existing:
        # One row per sailor per server: rejoining revives it so the streak and score carry over.
        existing.crew_id, existing.active, existing.display_name = row.id, True, display_name
        existing.joined_at = existing.last_active_at = now
    else:
        db.add(
            CrewMember(
                guild_id=guild_id, crew_id=row.id, user_id=user_id, display_name=display_name
            )
        )
    row.last_active_at = now
    await db.commit()
    return row


async def poach_member(db: AsyncSession, guild_id: int, captain_id: int, target_user_id: int):
    """Winner of a recent crew_member Davy Back Fight steals one sailor."""
    window = timedelta(hours=settings().poach_window_hours)
    my_crew = await db.scalar(
        select(ServerCrew).where(ServerCrew.guild_id == guild_id, ServerCrew.captain_user_id == captain_id)
    )
    if not my_crew:
        raise RuleError("Only a captain can poach.")
    fight = await db.scalar(
        select(DavyFight)
        .where(
            DavyFight.guild_id == guild_id,
            DavyFight.winner_id == my_crew.id,
            DavyFight.stake == "crew_member",
            DavyFight.state == FightState.COMPLETE,
            DavyFight.poached.is_(False),
            DavyFight.completed_at > datetime.now(UTC) - window,
        )
        .order_by(DavyFight.completed_at.desc())
    )
    if not fight:
        raise RuleError("No fresh victory to spend: win a crew_member stake fight first (48h window).")
    victim_id = fight.defender_id if fight.challenger_id == my_crew.id else fight.challenger_id
    victim = await db.get(ServerCrew, victim_id)
    if victim.captain_user_id == target_user_id:
        raise RuleError("A captain's oath binds them to their own deck.")
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id,
            CrewMember.user_id == target_user_id,
            CrewMember.crew_id == victim_id,
            CrewMember.active,
        )
    )
    if not member:
        raise RuleError("That sailor doesn't serve on the defeated crew.")
    if await roster_size(db, my_crew.id) >= my_crew.capacity:
        raise RuleError("Your deck is full — make room first.")
    member.crew_id = my_crew.id
    fight.poached = True
    assignment = await db.scalar(
        select(CharacterAssignment).where(
            CharacterAssignment.guild_id == guild_id,
            CharacterAssignment.user_id == target_user_id,
            CharacterAssignment.released_at.is_(None),
        )
    )
    if assignment:
        assignment.released_at = datetime.now(UTC)
    db.add(
        _story(
            guild_id,
            f"poach-{fight.id}",
            f"STOLEN AT SEA! {my_crew.name.upper()} CLAIM A SAILOR FROM {victim.name.upper()}!",
            f"The Davy Back Fight stakes were real. One member of {victim.name} now sails under the flag of {my_crew.name}.",
            "davy_back",
            crew_id=my_crew.id,
        )
    )
    await db.commit()
    return member, victim, fight


async def challenge(
    db: AsyncSession,
    guild_id: int,
    challenger_id: int,
    defender_id: int,
    stake: str = "berries",
    channel_id: int | None = None,
):
    if stake not in STAKES:
        raise RuleError("Unknown stake.")
    a, b = await db.get(ServerCrew, challenger_id), await db.get(ServerCrew, defender_id)
    if not a or not b or a.guild_id != guild_id or b.guild_id != guild_id or a.id == b.id:
        raise RuleError("Invalid crews.")
    now = datetime.now(UTC)
    if any(x and x > now for x in [a.protected_until, b.protected_until]):
        raise RuleError("A crew is still licking its wounds (protection active).")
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
        raise RuleError("Allied crews drink together — pick another target.")
    open_fight = await db.scalar(
        select(DavyFight.id).where(
            DavyFight.guild_id == guild_id,
            DavyFight.state.in_([FightState.PENDING, FightState.PREPARING]),
            or_(
                (DavyFight.challenger_id == a.id) | (DavyFight.defender_id == a.id),
                (DavyFight.challenger_id == b.id) | (DavyFight.defender_id == b.id),
            ),
        )
    )
    if open_fight:
        raise RuleError("One of these crews is already sailing toward a fight.")
    mandatory = b.state == CrewState.VULNERABLE
    if mandatory and await db.scalar(
        select(DavyFight.id).where(
            DavyFight.defender_id == b.id,
            DavyFight.mandatory,
            DavyFight.created_at > now - timedelta(days=14),
        )
    ):
        raise RuleError("This vulnerable crew already met its mandatory defence this fortnight.")
    pot = settings().berry_stake if stake == "berries" else 0
    if pot:
        broke = [c.name for c in (a, b) if c.weekly_bp < pot]
        if broke:
            raise RuleError(
                f"{' and '.join(broke)} can't cover the {pot} BP stake — go /sail and fill the chest!"
            )
        a.weekly_bp -= pot
        b.weekly_bp -= pot
    ac = await roster_size(db, a.id)
    bc = await roster_size(db, b.id)
    fight = DavyFight(
        guild_id=guild_id,
        challenger_id=a.id,
        defender_id=b.id,
        stake=stake,
        mandatory=mandatory,
        state=FightState.PREPARING if mandatory else FightState.PENDING,
        pot=pot,
        equalized_size=min(ac, bc),
        prepare_until=now + timedelta(hours=settings().davy_prepare_hours) if mandatory else None,
        channel_id=channel_id,
        rally={},
    )
    a.last_active_at = now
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
    fight.prepare_until = datetime.now(UTC) + timedelta(hours=settings().davy_prepare_hours)
    defender.last_active_at = datetime.now(UTC)
    await db.commit()
    return fight


async def complete_fight(
    db: AsyncSession,
    guild_id: int,
    fight_id: int,
    winner_id: int,
    rounds: list[dict] | None = None,
):
    fight = await db.get(DavyFight, fight_id)
    if not fight or fight.guild_id != guild_id or fight.state != FightState.PREPARING:
        raise RuleError("Fight cannot be settled from its current state.")
    if winner_id not in [fight.challenger_id, fight.defender_id]:
        raise RuleError("Winner did not participate in this fight.")
    winner = await db.get(ServerCrew, winner_id)
    loser = await db.get(
        ServerCrew, fight.defender_id if winner_id == fight.challenger_id else fight.challenger_id
    )
    now = datetime.now(UTC)
    if fight.pot:
        winner.weekly_bp += fight.pot * 2
    winner.wins += 1
    loser.losses += 1
    loser.protected_until = now + timedelta(days=3)
    loser.state = CrewState.RECOVERY
    fight.winner_id = winner.id
    fight.state = FightState.COMPLETE
    fight.completed_at = now
    fight.rounds = rounds
    stake_text = {
        "bragging_rights": "Bragging rights only — pride was the prize.",
        "berries": f"{fight.pot} BP stakes; winner takes the pot.",
        "crew_member": "Stakes were CREW. The winner has 48 hours to poach one sailor.",
    }[fight.stake]
    names = {winner.id: winner.name, loser.id: loser.name}
    play_by_play = " ".join(
        f"{GAMES[r['game']]}: {names[r['winner_id']]}." for r in rounds or []
    )
    await _pay_fighters(db, fight, winner, loser)
    db.add(
        _story(
            guild_id,
            f"davy-{fight.id}",
            random.choice(WIN_HEADLINES).format(
                w=winner.name.upper(), l=loser.name.upper(), n=fight.id
            ),
            f"{winner.name} defeated {loser.name} in a Davy Back Fight. {play_by_play} {stake_text}",
            "davy_back",
            crew_id=winner.id,
        )
    )
    promoted = _promote(winner)
    if promoted:
        db.add(
            _story(
                guild_id,
                f"promotion-{winner.id}",
                f"{winner.name.upper()} RISE TO {promoted.replace('_', ' ').upper()} RANK!",
                f"{winner.wins} Davy Back victories. The ship now carries {winner.capacity} sailors.",
                "crew",
                crew_id=winner.id,
            )
        )
    await db.commit()
    return fight


def _promote(crew: ServerCrew) -> CrewLevel | None:
    order = list(LEVELS)
    for wins, level in PROMOTIONS:
        if crew.wins >= wins and order.index(level) > order.index(CrewLevel(crew.level)):
            crew.level = level
            capacity, minimum = LEVELS[level]
            crew.capacity = max(crew.capacity, capacity)
            crew.minimum_roster = max(crew.minimum_roster, minimum)
            return level
    return None


async def _pay_fighters(db: AsyncSession, fight: DavyFight, winner: ServerCrew, loser: ServerCrew):
    """Everyone who rallied gets a poster bump; winners more. Captains always fought."""
    sailors = dict((fight.rally or {}).get("sailors", {}))
    sailors.setdefault(str(winner.captain_user_id), winner.id)
    sailors.setdefault(str(loser.captain_user_id), loser.id)
    for user_id, crew_id in sailors.items():
        member = await db.scalar(
            select(CrewMember).where(
                CrewMember.guild_id == fight.guild_id, CrewMember.user_id == int(user_id)
            )
        )
        if not member:
            continue
        won = crew_id == winner.id
        await raise_bounty(
            db,
            fight.guild_id,
            member.user_id,
            member.display_name,
            FIGHT_BOUNTY_WIN if won else FIGHT_BOUNTY_BRAVE,
            f"{'Won' if won else 'Fought bravely in'} Davy Back Fight #{fight.id}.",
        )


async def open_fights(db: AsyncSession, guild_id: int):
    rows = (
        await db.scalars(
            select(DavyFight)
            .where(
                DavyFight.guild_id == guild_id,
                DavyFight.state.in_([FightState.PENDING, FightState.PREPARING]),
            )
            .order_by(DavyFight.created_at.desc())
        )
    ).all()
    out = []
    for f in rows:
        challenger = await db.get(ServerCrew, f.challenger_id)
        defender = await db.get(ServerCrew, f.defender_id)
        out.append((f, challenger.name, defender.name))
    return out


async def leaderboard(db: AsyncSession, guild_id: int, limit: int = 10):
    return (
        await db.scalars(
            select(ServerCrew)
            .where(ServerCrew.guild_id == guild_id, ServerCrew.state.not_in([CrewState.DISBANDED]))
            .order_by(ServerCrew.weekly_bp.desc(), ServerCrew.wins.desc())
            .limit(limit)
        )
    ).all()


async def crew_profile(db: AsyncSession, guild_id: int, name: str):
    return await db.scalar(
        select(ServerCrew).where(
            ServerCrew.guild_id == guild_id, func.lower(ServerCrew.name) == name.casefold()
        )
    )


async def crew_members(db: AsyncSession, crew_id: int):
    return (
        await db.scalars(
            select(CrewMember)
            .where(CrewMember.crew_id == crew_id, CrewMember.active)
            .order_by(CrewMember.joined_at)
        )
    ).all()


async def weekly_maintenance(db: AsyncSession, guild_id: int):
    now = datetime.now(UTC)
    changed = []
    for crew in (
        await db.scalars(
            select(ServerCrew).where(
                ServerCrew.guild_id == guild_id,
                ServerCrew.state.not_in([CrewState.DISBANDED]),
            )
        )
    ).all():
        if crew.state == CrewState.RECOVERY and crew.protected_until and crew.protected_until <= now:
            crew.state = CrewState.ACTIVE
        undermanned = await roster_size(db, crew.id) < crew.minimum_roster
        inactive = crew.last_active_at < now - timedelta(days=14)
        if (undermanned or inactive) and crew.state in [CrewState.ACTIVE, CrewState.PROVISIONAL]:
            crew.state = CrewState.VULNERABLE
            changed.append(crew.id)
        elif not undermanned and not inactive and crew.state == CrewState.VULNERABLE:
            crew.state = CrewState.ACTIVE
            changed.append(crew.id)
    for member in (
        await db.scalars(
            select(CrewMember).where(
                CrewMember.guild_id == guild_id,
                CrewMember.active,
                CrewMember.last_active_at < now - timedelta(days=30),
            )
        )
    ).all():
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
            CountryAffiliation.user_id == user_id,
        )
    )
    if existing:
        raise RuleError("You already picked a country — loyalty is a pirate virtue.")
    row = CountryAffiliation(
        guild_id=guild_id,
        user_id=user_id,
        crew_id=member.crew_id,
        country_code=country_code.upper(),
        public_consent=public,
    )
    db.add(row)
    await db.commit()
    return row


async def set_influence(db: AsyncSession, guild_id: int, crew_id: int, country_code: str, value: float):
    row = await db.scalar(
        select(CountryInfluence).where(
            CountryInfluence.guild_id == guild_id,
            CountryInfluence.country_code == country_code,
            CountryInfluence.crew_id == crew_id,
        )
    )
    if not row:
        row = CountryInfluence(guild_id=guild_id, country_code=country_code, crew_id=crew_id)
        db.add(row)
    row.influence = value
    await db.commit()
    return row


async def resolve_territories(db: AsyncSession, guild_id: int):
    rows = (
        await db.scalars(
            select(CountryInfluence).where(CountryInfluence.guild_id == guild_id)
        )
    ).all()
    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(row.country_code, []).append(row)
    results = []
    for code, contenders in grouped.items():
        contenders.sort(key=lambda x: x.influence, reverse=True)
        lead = None
        for row in contenders:
            reps = await db.scalar(
                select(func.count())
                .select_from(CountryAffiliation)
                .where(
                    CountryAffiliation.guild_id == guild_id,
                    CountryAffiliation.country_code == code,
                    CountryAffiliation.crew_id == row.crew_id,
                )
            )
            if reps:
                lead = row
                break
        runner_up = next((r for r in contenders if r is not lead and r.crew_id != (lead.crew_id if lead else None)), None)
        if not lead or lead.influence < settings().territory_threshold:
            state, owner = "world_government", None
        elif (
            runner_up
            and runner_up.influence >= lead.influence * 0.9
            and await db.scalar(
                select(func.count())
                .select_from(CountryAffiliation)
                .where(
                    CountryAffiliation.guild_id == guild_id,
                    CountryAffiliation.country_code == code,
                    CountryAffiliation.crew_id == runner_up.crew_id,
                )
            )
        ):
            state, owner = "contested", None
        else:
            state, owner = "pirate_territory", lead.crew_id
        db.add(
            TerritoryHistory(
                guild_id=guild_id,
                country_code=code,
                state=state,
                crew_id=owner,
                score=lead.influence if lead else 0,
            )
        )
        results.append((code, state, owner))
        if owner:
            crew = await db.get(ServerCrew, owner)
            db.add(
                _story(
                    guild_id,
                    f"territory-{code.lower()}",
                    f"BIG NEWS! {crew.name.upper()} CLAIMS {code}!",
                    f"{crew.name} reached {lead.influence:.1f} influence in {code}. Fictional server game territory — not a political claim.",
                    "territory",
                    crew_id=owner,
                    country_code=code,
                )
            )
    await db.commit()
    return results


async def issue_bounty(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    member_name: str,
    amount: int,
    reason: str,
    issuer: int,
    avatar_url: str | None = None,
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
    row = Bounty(
        guild_id=guild_id,
        user_id=user_id,
        member_name=member_name,
        amount=amount,
        reason=reason,
        avatar_url=avatar_url,
        issued_by=issuer,
    )
    db.add(row)
    await db.commit()
    return row


async def bounty_board(db: AsyncSession, guild_id: int, limit: int = 10):
    return (
        await db.scalars(
            select(Bounty)
            .where(Bounty.guild_id == guild_id, Bounty.active)
            .order_by(Bounty.amount.desc())
            .limit(limit)
        )
    ).all()


async def declare_emergency(
    db: AsyncSession, guild_id: int, target: int, reason: str, issuer: int, hours: int = 72
):
    if not 24 <= hours <= 168:
        raise RuleError("Emergencies must last 24–168 hours.")
    row = GovernmentAction(
        guild_id=guild_id,
        kind="grand_line_emergency",
        target_crew_id=target,
        reason=reason,
        issued_by=issuer,
        ends_at=datetime.now(UTC) + timedelta(hours=hours),
        fair_terms={"equalized_teams": True, "one_defence_per_14_days": True},
    )
    db.add(row)
    crew = await db.get(ServerCrew, target)
    crew.state = CrewState.VULNERABLE
    crew.vulnerable_since = datetime.now(UTC)
    await db.commit()
    return row


# ------------------------------------------------------------- earned bounties


async def raise_bounty(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    member_name: str,
    amount: int,
    reason: str,
    avatar_url: str | None = None,
) -> tuple[int, int]:
    """Deeds push the poster up in place; Imu's decrees replace it outright."""
    row = await db.scalar(
        select(Bounty).where(Bounty.guild_id == guild_id, Bounty.user_id == user_id, Bounty.active)
    )
    if not row:
        row = Bounty(
            guild_id=guild_id, user_id=user_id, amount=0, issued_by=0, member_name=member_name
        )
        db.add(row)
    before = row.amount
    row.amount = before + amount
    row.reason = reason
    row.member_name = member_name
    if avatar_url:
        row.avatar_url = avatar_url
    if title(row.amount) != title(before):
        db.add(
            _story(
                guild_id,
                f"bounty-{user_id}",
                f"NEW POSTER! {member_name.upper()} IS NOW {title(row.amount).upper()}: ฿{row.amount:,}!",
                f"The World Government has revised the bounty on {member_name}. Latest offence: {reason}",
                "bounty",
            )
        )
    return before, row.amount


# --------------------------------------------------------------------- voyages


@dataclass
class SailReport:
    voyage: Voyage
    crew: ServerCrew
    streak: int
    bounty: int
    new_title: str | None
    country_code: str | None


async def sail(
    db: AsyncSession,
    guild_id: int,
    user_id: int,
    course: str,
    avatar_url: str | None = None,
    rng: random.Random | None = None,
) -> SailReport:
    if course not in COURSES:
        raise RuleError("Unknown course.")
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id, CrewMember.user_id == user_id, CrewMember.active
        )
    )
    if not member:
        raise RuleError("Join a crew before you set sail — /crew join or /crew create.")
    now = datetime.now(UTC)
    cooldown = timedelta(hours=settings().sail_cooldown_hours)
    if member.last_sailed_at and member.last_sailed_at > now - cooldown:
        ready = member.last_sailed_at + cooldown
        raise RuleError(f"Your ship is still docked for repairs. Next voyage <t:{int(ready.timestamp())}:R>.")
    keeps_streak = member.last_sailed_at and member.last_sailed_at > now - timedelta(hours=48)
    streak = member.sail_streak + 1 if keeps_streak else 1
    crew = await db.get(ServerCrew, member.crew_id)
    voyage = roll_voyage(course, member.display_name, streak, rng)

    member.sail_streak, member.last_sailed_at = streak, now
    member.last_active_at = crew.last_active_at = now
    member.contribution_score += 2 if voyage.success else 1
    crew.weekly_bp += voyage.chest

    bounty, new_title = 0, None
    if voyage.bounty:
        before, bounty = await raise_bounty(
            db, guild_id, user_id, member.display_name, voyage.bounty, voyage.story, avatar_url
        )
        new_title = title(bounty) if title(bounty) != title(before) else None
    else:
        current = await db.scalar(
            select(Bounty.amount).where(
                Bounty.guild_id == guild_id, Bounty.user_id == user_id, Bounty.active
            )
        )
        bounty = current or 0

    country = await db.scalar(
        select(CountryAffiliation).where(
            CountryAffiliation.guild_id == guild_id, CountryAffiliation.user_id == user_id
        )
    )
    if country and voyage.influence:
        country.crew_id = crew.id  # influence follows the sailor's current flag
        row = await db.scalar(
            select(CountryInfluence).where(
                CountryInfluence.guild_id == guild_id,
                CountryInfluence.country_code == country.country_code,
                CountryInfluence.crew_id == crew.id,
            )
        )
        if not row:
            row = CountryInfluence(
                guild_id=guild_id, country_code=country.country_code, crew_id=crew.id, influence=0
            )
            db.add(row)
        row.influence += voyage.influence
        row.updated_at = now

    if voyage.jackpot:
        db.add(
            _story(
                guild_id,
                f"jackpot-{user_id}",
                f"LEGENDARY HAUL! {member.display_name.upper()} OF THE {crew.name.upper()} STRIKES IT RICH!",
                voyage.story,
                "crew",
                crew_id=crew.id,
            )
        )
    await db.commit()
    return SailReport(
        voyage, crew, streak, bounty, new_title, country.country_code if country else None
    )


# ------------------------------------------------------------ playable Davy Back


async def rally(db: AsyncSession, guild_id: int, user_id: int, game: str):
    """Commit yourself to one of the three games. Each crew fields at most the equalized size."""
    if game not in GAMES:
        raise RuleError("Pick donut, groggy or combat.")
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id, CrewMember.user_id == user_id, CrewMember.active
        )
    )
    if not member:
        raise RuleError("Only crew members can rally.")
    fight = await db.scalar(
        select(DavyFight).where(
            DavyFight.guild_id == guild_id,
            DavyFight.state == FightState.PREPARING,
            or_(DavyFight.challenger_id == member.crew_id, DavyFight.defender_id == member.crew_id),
        )
    )
    if not fight:
        raise RuleError("Your crew has no fight in preparation. Accepted fights open the rally.")
    state = fight.rally or {}
    sailors = dict(state.get("sailors", {}))
    power = {k: dict(v) for k, v in state.get("power", {}).items()}
    if str(user_id) in sailors:
        raise RuleError("You already rallied for this fight. Trust your crewmates!")
    mine = str(member.crew_id)
    if sum(1 for c in sailors.values() if c == member.crew_id) >= max(fight.equalized_size, 1):
        raise RuleError(
            f"Fair terms: each side fields {fight.equalized_size} sailors and yours are all in."
        )
    crew = await db.get(ServerCrew, member.crew_id)
    strength = 2 if game == "combat" and crew.captain_user_id == user_id else 1
    power.setdefault(mine, {})
    power[mine][game] = power[mine].get(game, 0) + strength
    sailors[str(user_id)] = member.crew_id
    fight.rally = {"power": power, "sailors": sailors}  # reassign so the JSON column is flushed
    member.last_active_at = crew.last_active_at = datetime.now(UTC)
    await db.commit()
    return fight, crew, strength


async def resolve_due_fights(
    db: AsyncSession, rng: random.Random | None = None, now: datetime | None = None
):
    """Play out every fight whose preparation window closed. Returns (fight, winner, loser)."""
    now = now or datetime.now(UTC)
    due = (
        await db.scalars(
            select(DavyFight).where(
                DavyFight.state == FightState.PREPARING, DavyFight.prepare_until <= now
            )
        )
    ).all()
    results = []
    for fight in due:
        power = (fight.rally or {}).get("power", {})
        winner_id, rounds = play_rounds(power, fight.challenger_id, fight.defender_id, rng)
        await complete_fight(db, fight.guild_id, fight.id, winner_id, rounds)
        loser_id = fight.defender_id if winner_id == fight.challenger_id else fight.challenger_id
        results.append(
            (fight, await db.get(ServerCrew, winner_id), await db.get(ServerCrew, loser_id))
        )
    return results


async def expire_stale_challenges(db: AsyncSession, now: datetime | None = None):
    """Unanswered challenges lapse and refund the pot, so ignoring one can't freeze a crew."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=settings().challenge_expiry_hours)
    stale = (
        await db.scalars(
            select(DavyFight).where(
                DavyFight.state == FightState.PENDING, DavyFight.created_at <= cutoff
            )
        )
    ).all()
    for fight in stale:
        fight.state = FightState.EXPIRED
        if fight.pot:
            for crew_id in (fight.challenger_id, fight.defender_id):
                (await db.get(ServerCrew, crew_id)).weekly_bp += fight.pot
    await db.commit()
    return stale


# -------------------------------------------------------------- boycott pledges


def _clean_target(target: str) -> str:
    cleaned = " ".join(target.replace("@", "").split())
    if not 2 <= len(cleaned) <= 100:
        raise RuleError("Describe your pledge in 2–100 characters.")
    return cleaned


async def take_pledge(
    db: AsyncSession, guild_id: int, user_id: int, target: str, public: bool = False
) -> BoycottPledge:
    target = _clean_target(target)
    active = (
        await db.scalars(
            select(BoycottPledge).where(
                BoycottPledge.guild_id == guild_id,
                BoycottPledge.user_id == user_id,
                BoycottPledge.active,
            )
        )
    ).all()
    if len(active) >= MAX_PLEDGES:
        raise RuleError(f"A pirate keeps at most {MAX_PLEDGES} oaths at once. Drop one first.")
    if any(p.target.casefold() == target.casefold() for p in active):
        raise RuleError("You already carry that pledge.")
    row = BoycottPledge(guild_id=guild_id, user_id=user_id, target=target, public=public)
    db.add(row)
    await db.commit()
    return row


async def my_pledges(db: AsyncSession, guild_id: int, user_id: int):
    return (
        await db.scalars(
            select(BoycottPledge)
            .where(
                BoycottPledge.guild_id == guild_id,
                BoycottPledge.user_id == user_id,
                BoycottPledge.active,
            )
            .order_by(BoycottPledge.pledged_at)
        )
    ).all()


async def drop_pledge(db: AsyncSession, guild_id: int, user_id: int, pledge_id: int):
    row = await db.get(BoycottPledge, pledge_id)
    if not row or row.guild_id != guild_id or row.user_id != user_id or not row.active:
        raise RuleError("No active pledge with that number.")
    row.active = False
    row.ended_at = datetime.now(UTC)
    await db.commit()
    return row


@dataclass
class PledgeReport:
    kept: int
    best_streak: int
    bounty: int
    milestones: list[int]


async def keep_pledges(
    db: AsyncSession, guild_id: int, user_id: int, display_name: str, avatar_url: str | None = None
) -> PledgeReport:
    """Daily honor check-in. Reward is flat per day, however many pledges you hold."""
    pledges = await my_pledges(db, guild_id, user_id)
    if not pledges:
        raise RuleError("You hold no pledges. Take one with /pledge take.")
    now = datetime.now(UTC)
    cooldown = timedelta(hours=settings().sail_cooldown_hours)
    if all(p.last_kept_at and p.last_kept_at > now - cooldown for p in pledges):
        raise RuleError("You already renewed your word today. Come back tomorrow.")
    milestones = []
    for p in pledges:
        if p.last_kept_at and p.last_kept_at > now - cooldown:
            continue
        p.streak = p.streak + 1 if p.last_kept_at and p.last_kept_at > now - timedelta(hours=48) else 1
        p.days_kept += 1
        p.last_kept_at = now
        if p.streak in PLEDGE_MILESTONES:
            milestones.append(p.streak)
            if p.public:
                db.add(
                    _story(
                        guild_id,
                        f"pledge-{p.id}-{p.streak}",
                        f"A PIRATE'S WORD! {display_name.upper()} HOLDS FAST FOR {p.streak} DAYS!",
                        f"{display_name} has kept a personal pledge for {p.streak} straight days. "
                        "Morgans respects a sailor who keeps their word.",
                        "pledge",
                    )
                )
    best = max(p.streak for p in pledges)
    member = await db.scalar(
        select(CrewMember).where(
            CrewMember.guild_id == guild_id, CrewMember.user_id == user_id, CrewMember.active
        )
    )
    if member:
        member.contribution_score += 1
        member.last_active_at = now
    _, bounty = await raise_bounty(
        db,
        guild_id,
        user_id,
        display_name,
        PLEDGE_BOUNTY,
        f"Kept their word for {best} straight days.",
        avatar_url,
    )
    await db.commit()
    return PledgeReport(len(pledges), best, bounty, sorted(set(milestones)))
