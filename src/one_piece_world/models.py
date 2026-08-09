from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class CrewLevel(StrEnum):
    ROOKIE = "rookie"
    GRAND_LINE = "grand_line"
    SUPERNOVA = "supernova"
    EMPEROR = "emperor"


class CrewState(StrEnum):
    PROVISIONAL = "provisional"
    ACTIVE = "active"
    VULNERABLE = "vulnerable"
    RECOVERY = "recovery"
    DISBANDED = "disbanded"


class Spoiler(StrEnum):
    ANIME = "anime"
    MANGA = "manga"
    RESTRICTED = "restricted"


class FightState(StrEnum):
    PENDING = "pending"
    PREPARING = "preparing"
    ACTIVE = "active"
    REVIEW = "review"
    COMPLETE = "complete"
    REJECTED = "rejected"


class CanonCrew(Base):
    __tablename__ = "canon_crews"
    id: Mapped[int] = mapped_column(primary_key=True)
    wiki_page_id: Mapped[int | None] = mapped_column(unique=True)
    wiki_url: Mapped[str | None] = mapped_column(Text)
    continuity: Mapped[str] = mapped_column(String(20), default="canon")
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    official_name: Mapped[str] = mapped_column(String(150), unique=True)
    former_names: Mapped[list] = mapped_column(JSON, default=list)
    captain_name: Mapped[str | None] = mapped_column(String(150))
    ships: Mapped[list] = mapped_column(JSON, default=list)
    jolly_roger_url: Mapped[str | None] = mapped_column(Text)
    alliances: Mapped[list] = mapped_column(JSON, default=list)
    former_alliances: Mapped[list] = mapped_column(JSON, default=list)
    territories: Mapped[list] = mapped_column(JSON, default=list)
    bases: Mapped[list] = mapped_column(JSON, default=list)
    canon_status: Mapped[str] = mapped_column(String(30), default="unknown")
    anime_debut: Mapped[str | None] = mapped_column(String(100))
    manga_debut: Mapped[str | None] = mapped_column(String(100))
    divisions: Mapped[list] = mapped_column(JSON, default=list)
    subordinate_crews: Mapped[list] = mapped_column(JSON, default=list)
    named_count: Mapped[int] = mapped_column(default=0)
    unnamed_confirmed: Mapped[bool] = mapped_column(default=False)
    estimated_size: Mapped[int | None]
    canon_source: Mapped[str] = mapped_column(Text)
    verified_on: Mapped[date] = mapped_column(Date)
    spoiler_level: Mapped[str] = mapped_column(String(20), default=Spoiler.ANIME)


class CanonCharacter(Base):
    __tablename__ = "canon_characters"
    __table_args__ = (UniqueConstraint("crew_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    crew_id: Mapped[int] = mapped_column(ForeignKey("canon_crews.id"))
    name: Mapped[str] = mapped_column(String(150))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    role: Mapped[str] = mapped_column(String(100))
    rank: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), default="active")
    current_member: Mapped[bool] = mapped_column(default=True)
    canon_kind: Mapped[str] = mapped_column(String(30), default="canon_named")
    bounty: Mapped[int | None] = mapped_column(BigInteger)
    previous_bounties: Mapped[list] = mapped_column(JSON, default=list)
    image_url: Mapped[str | None] = mapped_column(Text)
    selectable: Mapped[bool] = mapped_column(default=True)
    senior: Mapped[bool] = mapped_column(default=False)
    minimum_contribution: Mapped[int] = mapped_column(default=0)
    history: Mapped[list] = mapped_column(JSON, default=list)
    spoiler_level: Mapped[str] = mapped_column(String(20), default=Spoiler.ANIME)


class MembershipHistory(Base):
    __tablename__ = "membership_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    character_id: Mapped[int] = mapped_column(ForeignKey("canon_characters.id"))
    crew_name: Mapped[str] = mapped_column(String(150))
    role: Mapped[str | None] = mapped_column(String(100))
    started: Mapped[str | None] = mapped_column(String(100))
    ended: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(Text)


class ServerCrew(Base):
    __tablename__ = "server_crews"
    __table_args__ = (
        UniqueConstraint("guild_id", "name"),
        UniqueConstraint("guild_id", "canon_crew_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(150))
    canon_crew_id: Mapped[int | None] = mapped_column(ForeignKey("canon_crews.id"))
    captain_user_id: Mapped[int] = mapped_column(BigInteger)
    captain_name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(7), default="#64748b")
    jolly_roger_url: Mapped[str | None] = mapped_column(Text)
    values: Mapped[list] = mapped_column(JSON, default=list)
    level: Mapped[str] = mapped_column(String(20), default=CrewLevel.ROOKIE)
    capacity: Mapped[int] = mapped_column(default=6)
    minimum_roster: Mapped[int] = mapped_column(default=4)
    state: Mapped[str] = mapped_column(String(20), default=CrewState.PROVISIONAL)
    role_id: Mapped[int | None] = mapped_column(BigInteger)
    channel_id: Mapped[int | None] = mapped_column(BigInteger)
    weekly_bp: Mapped[int] = mapped_column(default=0)
    legendary_flag: Mapped[bool] = mapped_column(default=False)
    provisional_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    vulnerable_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    protected_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CrewMember(Base):
    __tablename__ = "crew_members"
    __table_args__ = (UniqueConstraint("guild_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    user_id: Mapped[int] = mapped_column(BigInteger)
    display_name: Mapped[str] = mapped_column(String(150))
    active: Mapped[bool] = mapped_column(default=True)
    interests: Mapped[list] = mapped_column(JSON, default=list)
    contribution_score: Mapped[int] = mapped_column(default=0)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CharacterAssignment(Base):
    __tablename__ = "character_assignments"
    __table_args__ = (
        UniqueConstraint("guild_id", "user_id"),
        UniqueConstraint("guild_id", "character_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    user_id: Mapped[int] = mapped_column(BigInteger)
    character_id: Mapped[int | None] = mapped_column(ForeignKey("canon_characters.id"))
    original_name: Mapped[str | None] = mapped_column(String(150))
    position: Mapped[str] = mapped_column(String(100))
    primary: Mapped[bool] = mapped_column(default=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CrewRating(Base):
    __tablename__ = "crew_ratings"
    id: Mapped[int] = mapped_column(primary_key=True)
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"), unique=True)
    seasonal_bp: Mapped[float] = mapped_column(default=0)
    event_score: Mapped[float] = mapped_column(default=0)
    roster_score: Mapped[float] = mapped_column(default=0)
    match_score: Mapped[float] = mapped_column(default=0)
    rating: Mapped[float] = mapped_column(default=0)
    tier: Mapped[str] = mapped_column(String(30), default="bronze")
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DavyFight(Base):
    __tablename__ = "davy_fights"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    challenger_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    defender_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    kind: Mapped[str] = mapped_column(String(30), default="standard")
    reward: Mapped[str] = mapped_column(String(50), default="recognition")
    state: Mapped[str] = mapped_column(String(20), default=FightState.PENDING)
    mandatory: Mapped[bool] = mapped_column(default=False)
    challenger_deposit: Mapped[int] = mapped_column(default=0)
    defender_deposit: Mapped[int] = mapped_column(default=0)
    equalized_size: Mapped[int] = mapped_column(default=0)
    prepare_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("server_crews.id"))
    disputed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FightRound(Base):
    __tablename__ = "fight_rounds"
    __table_args__ = (UniqueConstraint("fight_id", "number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    fight_id: Mapped[int] = mapped_column(ForeignKey("davy_fights.id"))
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(150))
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("server_crews.id"))
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class Alliance(Base):
    __tablename__ = "alliances"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(150))
    founded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    achievements: Mapped[list] = mapped_column(JSON, default=list)
    victories: Mapped[int] = mapped_column(default=0)
    defeats: Mapped[int] = mapped_column(default=0)


class AllianceMember(Base):
    __tablename__ = "alliance_members"
    __table_args__ = (UniqueConstraint("alliance_id", "crew_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    alliance_id: Mapped[int] = mapped_column(ForeignKey("alliances.id"))
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    accepted: Mapped[bool] = mapped_column(default=False)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CountryAffiliation(Base):
    __tablename__ = "country_affiliations"
    __table_args__ = (UniqueConstraint("guild_id", "season", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    season: Mapped[str] = mapped_column(String(30))
    user_id: Mapped[int] = mapped_column(BigInteger)
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    country_code: Mapped[str] = mapped_column(String(2))
    public_consent: Mapped[bool] = mapped_column(default=False)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CountryInfluence(Base):
    __tablename__ = "country_influence"
    __table_args__ = (UniqueConstraint("guild_id", "season", "country_code", "crew_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    season: Mapped[str] = mapped_column(String(30))
    country_code: Mapped[str] = mapped_column(String(2))
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    verified_work: Mapped[float] = mapped_column(default=0)
    contributions: Mapped[float] = mapped_column(default=0)
    events: Mapped[float] = mapped_column(default=0)
    community: Mapped[float] = mapped_column(default=0)
    score: Mapped[float] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TerritoryHistory(Base):
    __tablename__ = "territory_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    season: Mapped[str] = mapped_column(String(30))
    country_code: Mapped[str] = mapped_column(String(2))
    state: Mapped[str] = mapped_column(String(30))
    crew_id: Mapped[int | None] = mapped_column(ForeignKey("server_crews.id"))
    score: Mapped[float] = mapped_column(default=0)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Bounty(Base):
    __tablename__ = "bounties"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    amount: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(Text)
    issued_by: Mapped[int] = mapped_column(BigInteger)
    active: Mapped[bool] = mapped_column(default=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class GovernmentAction(Base):
    __tablename__ = "government_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(50))
    target_crew_id: Mapped[int | None] = mapped_column(ForeignKey("server_crews.id"))
    reason: Mapped[str] = mapped_column(Text)
    fair_terms: Mapped[dict] = mapped_column(JSON, default=dict)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_by: Mapped[int] = mapped_column(BigInteger)


class Contribution(Base):
    __tablename__ = "contributions"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    crew_id: Mapped[int] = mapped_column(ForeignKey("server_crews.id"))
    country_code: Mapped[str | None] = mapped_column(String(2))
    kind: Mapped[str] = mapped_column(String(30))
    points: Mapped[float]
    evidence_url: Mapped[str | None] = mapped_column(Text)
    verified_by: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    slug: Mapped[str] = mapped_column(String(180), unique=True)
    headline: Mapped[str] = mapped_column(String(250))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(50))
    crew_id: Mapped[int | None] = mapped_column(ForeignKey("server_crews.id"))
    country_code: Mapped[str | None] = mapped_column(String(2))
    published: Mapped[bool] = mapped_column(default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Consent(Base):
    __tablename__ = "public_consents"
    __table_args__ = (UniqueConstraint("guild_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    show_name: Mapped[bool] = mapped_column(default=False)
    show_country: Mapped[bool] = mapped_column(default=False)
    show_projects: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
