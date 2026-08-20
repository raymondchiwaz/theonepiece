from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import discord
import pycountry
from discord import app_commands
from discord.ext import commands, tasks
from sqlalchemy import func, select

from .config import settings
from .db import Session
from .models import (
    Alliance,
    AllianceMember,
    Article,
    CanonCharacter,
    CanonCrew,
    CountryInfluence,
    CrewMember,
    ServerCrew,
)
from .services import (
    RuleError,
    accept_fight,
    affiliate_country,
    canon_crews,
    challenge,
    claim_crew,
    complete_fight,
    create_custom_crew,
    declare_emergency,
    issue_bounty,
    resolve_territories,
    role_suggestions,
    select_character,
    weekly_maintenance,
)


def guild_scope():
    return discord.Object(id=settings().discord_guild_id) if settings().discord_guild_id else None


async def reply(interaction: discord.Interaction, text: str, ephemeral: bool = True):
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=ephemeral)
    else:
        await interaction.response.send_message(text, ephemeral=ephemeral)


def staff(interaction: discord.Interaction) -> bool:
    member = interaction.user
    return bool(
        getattr(member, "guild_permissions", None) and member.guild_permissions.manage_guild
    ) or bool(
        settings().staff_role_id
        and any(r.id == settings().staff_role_id for r in getattr(member, "roles", []))
    )


class WorldBot(commands.Bot):
    def __init__(self, name: str):
        super().__init__(command_prefix="!", intents=discord.Intents(guilds=True, members=True))
        self.world_name = name
        self.background_loops = []

    async def setup_hook(self):
        scope = guild_scope()
        if scope:
            self.tree.copy_global_to(guild=scope)
            await self.tree.sync(guild=scope)
        else:
            await self.tree.sync()
        for loop in self.background_loops:
            loop.start()

    async def on_ready(self):
        print(f"{self.world_name} ready as {self.user}")


def make_chopper() -> WorldBot:
    bot = WorldBot("Chopper")
    crew = app_commands.Group(name="crew", description="Create and manage playable crews")
    character = app_commands.Group(name="character", description="Playable character slots")
    alliance = app_commands.Group(name="alliance", description="Pirate alliances")
    country = app_commands.Group(name="country", description="Seasonal fictional territories")
    davy = app_commands.Group(name="davy", description="Davy Back Fights")

    @crew.command(name="available", description="Show claimable anime-safe canon crews")
    async def available(i: discord.Interaction, manga_spoilers: bool = False):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            rows = await canon_crews(db, i.guild_id, manga_spoilers and staff(i))
        await reply(
            i,
            "🏴 **Choose a crew to claim**\n"
            + "\n".join(f"{c.official_name} — {s.title()}" for c, s in rows)[:1900],
        )

    @crew.command(name="claim", description="Claim an available canonical crew")
    async def claim(i: discord.Interaction, crew_name: str, level: str = "rookie"):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                canon = await db.scalar(
                    select(CanonCrew).where(
                        func.lower(CanonCrew.official_name) == crew_name.casefold()
                    )
                )
                if not canon:
                    raise RuleError("Use the official crew name shown by /crew available.")
                from .models import CrewLevel

                row = await claim_crew(
                    db, i.guild_id, i.user.id, i.user.display_name, canon.id, CrewLevel(level)
                )
                role = await i.guild.create_role(
                    name=row.name,
                    colour=discord.Colour.from_str(row.color),
                    reason="Canonical crew claim",
                )
                overwrites = {
                    i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                }
                channel = await i.guild.create_text_channel(
                    f"recruit-{row.name.lower().replace(' ', '-')[:70]}",
                    overwrites=overwrites,
                    reason="Crew recruitment",
                )
                await i.user.add_roles(role, reason="Crew captain")
                row.role_id = role.id
                row.channel_id = channel.id
                await db.commit()
            await reply(
                i,
                f"🏴 **{row.name} claimed!** Provisional for 7 days. Recruit at least {row.minimum_roster} active members. {channel.mention}",
            )
        except (RuleError, ValueError, discord.HTTPException) as e:
            await reply(i, f"Could not claim crew: {e}")

    @crew.command(name="create", description="Create an original crew")
    async def create(
        i: discord.Interaction,
        name: str,
        captain_name: str,
        description: str,
        colour: str = "#64748b",
        values: str = "",
        roster_size: int = 6,
        jolly_roger_url: str | None = None,
    ):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                row = await create_custom_crew(
                    db,
                    i.guild_id,
                    i.user.id,
                    i.user.display_name,
                    name,
                    captain_name,
                    description,
                    colour,
                    [x.strip() for x in values.split(",") if x.strip()],
                    roster_size,
                )
                row.jolly_roger_url = jolly_roger_url
                role = await i.guild.create_role(name=name, colour=discord.Colour.from_str(colour))
                await i.user.add_roles(role)
                row.role_id = role.id
                overwrites = {
                    i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                }
                channel = await i.guild.create_text_channel(
                    f"crew-{name.lower().replace(' ', '-')[:70]}",
                    overwrites=overwrites,
                    reason="Crew private channel",
                )
                row.channel_id = channel.id
                await db.commit()
            await reply(
                i, f"🏴 **{name}** created. Recruit {row.minimum_roster} members within 7 days. {channel.mention}"
            )
        except (RuleError, ValueError, discord.HTTPException) as e:
            await reply(i, f"Could not create crew: {e}")

    @crew.command(name="join", description="Join a crew with room in its roster")
    async def join(i: discord.Interaction, crew_name: str):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                row = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id,
                        func.lower(ServerCrew.name) == crew_name.casefold(),
                    )
                )
                if not row:
                    raise RuleError("Crew not found.")
                count = await db.scalar(
                    select(func.count())
                    .select_from(CrewMember)
                    .where(CrewMember.crew_id == row.id, CrewMember.active)
                )
                if count >= row.capacity:
                    raise RuleError("That crew is full.")
                if await db.scalar(
                    select(CrewMember.id).where(
                        CrewMember.guild_id == i.guild_id, CrewMember.user_id == i.user.id
                    )
                ):
                    raise RuleError("You already belong to a crew.")
                db.add(
                    CrewMember(
                        guild_id=i.guild_id,
                        crew_id=row.id,
                        user_id=i.user.id,
                        display_name=i.user.display_name,
                    )
                )
                await db.commit()
                if row.role_id:
                    await i.user.add_roles(i.guild.get_role(row.role_id))
            await reply(i, f"Welcome to **{row.name}**.")
        except (RuleError, discord.HTTPException) as e:
            await reply(i, str(e))

    @crew.command(name="channel", description="Create a private text channel for your crew")
    async def crew_channel(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                crew = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id,
                        ServerCrew.captain_user_id == i.user.id,
                    )
                )
                if not crew:
                    raise RuleError("Only a crew captain can create a crew channel.")
                if crew.channel_id:
                    existing = i.guild.get_channel(crew.channel_id)
                    if existing:
                        raise RuleError(
                            f"Your crew already has a channel: {existing.mention}"
                        )
                role = i.guild.get_role(crew.role_id)
                if not role:
                    role = await i.guild.create_role(
                        name=crew.name,
                        colour=discord.Colour.from_str(crew.color or "#64748b"),
                        reason="Crew channel setup",
                    )
                    crew.role_id = role.id
                overwrites = {
                    i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                }
                channel = await i.guild.create_text_channel(
                    f"crew-{crew.name.lower().replace(' ', '-')[:70]}",
                    overwrites=overwrites,
                    reason="Crew private channel",
                )
                crew.channel_id = channel.id
                await db.commit()
            await reply(i, f"Private channel created: {channel.mention}")
        except RuleError as e:
            await reply(i, str(e))

    @crew.command(name="recruitment-crisis", description="Open a voluntary Recruitment Fight")
    async def crisis(i: discord.Interaction, opponent: str):
        await i.response.defer()
        async with Session() as db:
            own = await db.scalar(
                select(ServerCrew).where(
                    ServerCrew.guild_id == i.guild_id, ServerCrew.captain_user_id == i.user.id
                )
            )
            other = await db.scalar(
                select(ServerCrew).where(
                    ServerCrew.guild_id == i.guild_id,
                    func.lower(ServerCrew.name) == opponent.casefold(),
                )
            )
            try:
                if not own or not other:
                    raise RuleError("Captain or opponent crew not found.")
                f = await challenge(
                    db, i.guild_id, own.id, other.id, "recruitment", "recruitment_right"
                )
                await reply(
                    i, f"Recruitment Fight #{f.id} opened. Any invitation remains voluntary.", False
                )
            except RuleError as e:
                await reply(i, str(e))

    @alliance.command(
        name="propose", description="Propose an official alliance of two to four crews"
    )
    async def propose_alliance(i: discord.Interaction, name: str, invited_crews: str):
        await i.response.defer()
        try:
            async with Session() as db:
                own = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id, ServerCrew.captain_user_id == i.user.id
                    )
                )
                if not own:
                    raise RuleError("Only a recognised captain can propose an alliance.")
                names = [x.strip().casefold() for x in invited_crews.split(",") if x.strip()]
                targets = (
                    await db.scalars(
                        select(ServerCrew).where(
                            ServerCrew.guild_id == i.guild_id,
                            func.lower(ServerCrew.name).in_(names),
                        )
                    )
                ).all()
                unique = {x.id: x for x in [own, *targets]}
                if len(unique) < 2 or len(unique) > 4 or len(targets) != len(set(names)):
                    raise RuleError("Name one to three valid, distinct crews separated by commas.")
                active_members = (
                    await db.scalars(
                        select(AllianceMember.crew_id)
                        .join(Alliance)
                        .where(
                            Alliance.guild_id == i.guild_id,
                            Alliance.status == "active",
                            AllianceMember.left_at.is_(None),
                        )
                    )
                ).all()
                if any(x in active_members for x in unique):
                    raise RuleError("One of these crews already has an active alliance.")
                row = Alliance(guild_id=i.guild_id, name=name)
                db.add(row)
                await db.flush()
                for cid in unique:
                    db.add(
                        AllianceMember(
                            alliance_id=row.id,
                            crew_id=cid,
                            accepted=cid == own.id,
                            joined_at=datetime.now(UTC) if cid == own.id else None,
                        )
                    )
                await db.commit()
            await reply(
                i,
                f"Alliance **{name}** proposed. Every invited captain must use `/alliance accept {row.id}`.",
                False,
            )
        except RuleError as e:
            await reply(i, str(e))

    @alliance.command(name="accept", description="Accept an alliance invitation as captain")
    async def accept_alliance(i: discord.Interaction, alliance_id: int):
        await i.response.defer()
        try:
            async with Session() as db:
                own = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id, ServerCrew.captain_user_id == i.user.id
                    )
                )
                row = await db.get(Alliance, alliance_id)
                if not own or not row or row.guild_id != i.guild_id or row.status != "pending":
                    raise RuleError("No pending invitation found.")
                membership = await db.scalar(
                    select(AllianceMember).where(
                        AllianceMember.alliance_id == row.id, AllianceMember.crew_id == own.id
                    )
                )
                if not membership:
                    raise RuleError("Your crew was not invited.")
                membership.accepted = True
                membership.joined_at = datetime.now(UTC)
                await db.flush()
                pending = await db.scalar(
                    select(func.count())
                    .select_from(AllianceMember)
                    .where(AllianceMember.alliance_id == row.id, AllianceMember.accepted.is_(False))
                )
                if not pending:
                    row.status = "active"
                await db.commit()
            await reply(i, f"**{own.name}** accepted. Alliance status: {row.status}.", False)
        except RuleError as e:
            await reply(i, str(e))

    @character.command(name="available", description="Show open characters in your crew")
    async def characters(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            m = await db.scalar(
                select(CrewMember).where(
                    CrewMember.guild_id == i.guild_id, CrewMember.user_id == i.user.id
                )
            )
            c = await db.get(ServerCrew, m.crew_id) if m else None
            if not c or not c.canon_crew_id:
                return await reply(i, "Your crew uses original characters.")
            chars = (
                await db.scalars(
                    select(CanonCharacter).where(
                        CanonCharacter.crew_id == c.canon_crew_id, CanonCharacter.selectable
                    )
                )
            ).all()
            from .models import CharacterAssignment

            used = set(
                (
                    await db.scalars(
                        select(CharacterAssignment.character_id).where(
                            CharacterAssignment.guild_id == i.guild_id,
                            CharacterAssignment.released_at.is_(None),
                        )
                    )
                ).all()
            )
        await reply(
            i,
            f"**{c.name}**\n"
            + "\n".join(
                f"{x.role}: {x.name} — {'Claimed' if x.id in used else 'Available'}" for x in chars
            ),
        )

    @character.command(name="select", description="Select an open canonical character")
    async def choose(i: discord.Interaction, name: str):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                ch = await db.scalar(
                    select(CanonCharacter).where(func.lower(CanonCharacter.name) == name.casefold())
                )
                if not ch:
                    raise RuleError("Character not found.")
                await select_character(db, i.guild_id, i.user.id, ch.id)
            await reply(i, f"You now play **{ch.name}**, {ch.role}.")
        except RuleError as e:
            await reply(i, str(e))

    @character.command(
        name="create", description="Create your primary original character in a custom crew"
    )
    async def create_character(i: discord.Interaction, name: str, position: str):
        await i.response.defer(ephemeral=True)
        from .models import CharacterAssignment

        async with Session() as db:
            member = await db.scalar(
                select(CrewMember).where(
                    CrewMember.guild_id == i.guild_id,
                    CrewMember.user_id == i.user.id,
                    CrewMember.active,
                )
            )
            crew_row = await db.get(ServerCrew, member.crew_id) if member else None
            if not crew_row or crew_row.canon_crew_id:
                return await reply(i, "Original characters are for custom crews only.")
            existing = await db.scalar(
                select(CharacterAssignment.id).where(
                    CharacterAssignment.guild_id == i.guild_id,
                    CharacterAssignment.user_id == i.user.id,
                    CharacterAssignment.released_at.is_(None),
                )
            )
            if existing:
                return await reply(i, "You already have a primary character.")
            duplicate = await db.scalar(
                select(CharacterAssignment.id).where(
                    CharacterAssignment.guild_id == i.guild_id,
                    func.lower(CharacterAssignment.original_name) == name.casefold(),
                    CharacterAssignment.released_at.is_(None),
                )
            )
            if duplicate:
                return await reply(i, "That original character name is already in use.")
            db.add(
                CharacterAssignment(
                    guild_id=i.guild_id,
                    crew_id=crew_row.id,
                    user_id=i.user.id,
                    original_name=name,
                    position=position,
                )
            )
            await db.commit()
        await reply(i, f"Original character **{name}** created as **{position}**.")

    @character.command(
        name="suggest", description="Get role suggestions without automatic senior assignment"
    )
    async def suggest(i: discord.Interaction, interests: str):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            m = await db.scalar(
                select(CrewMember).where(
                    CrewMember.guild_id == i.guild_id, CrewMember.user_id == i.user.id
                )
            )
            score = m.contribution_score if m else 0
        await reply(
            i,
            "Chopper suggests: "
            + ", ".join(role_suggestions(interests.split(","), score))
            + ". The final choice is yours.",
        )

    @davy.command(name="challenge", description="Challenge a fairly matched crew")
    async def fight(i: discord.Interaction, defender: str, reward: str = "recognition"):
        await i.response.defer()
        try:
            async with Session() as db:
                a = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id, ServerCrew.captain_user_id == i.user.id
                    )
                )
                b = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id,
                        func.lower(ServerCrew.name) == defender.casefold(),
                    )
                )
                if not a or not b:
                    raise RuleError("Captain or defender not found.")
                f = await challenge(db, i.guild_id, a.id, b.id, reward=reward)
            await reply(
                i,
                f"⚔️ Fight #{f.id}: deposits {f.challenger_deposit}/{f.defender_deposit} BP; {f.equalized_size} competitors per side.",
                False,
            )
        except RuleError as e:
            await reply(i, str(e))

    @davy.command(name="accept", description="Accept a pending challenge as the defending captain")
    async def accept(i: discord.Interaction, fight_id: int):
        await i.response.defer()
        try:
            async with Session() as db:
                row = await accept_fight(db, i.guild_id, fight_id, i.user.id)
            await reply(i, f"Fight #{row.id} accepted. Both crews have 48 hours to prepare.", False)
        except RuleError as e:
            await reply(i, str(e))

    @davy.command(
        name="result", description="Staff: record the reviewed winner and settle deposits"
    )
    async def result(i: discord.Interaction, fight_id: int, winner_crew: str):
        if not staff(i):
            return await reply(i, "This command requires staff authority.")
        await i.response.defer()
        try:
            async with Session() as db:
                winner = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id,
                        func.lower(ServerCrew.name) == winner_crew.casefold(),
                    )
                )
                if not winner:
                    raise RuleError("Winner crew not found.")
                row = await complete_fight(db, i.guild_id, fight_id, winner.id)
            await reply(
                i,
                f"Fight #{row.id} settled. Deposits and recovery protection were applied; Morgans has a draft report.",
                False,
            )
        except RuleError as e:
            await reply(i, str(e))

    @country.command(
        name="affiliate",
        description="Opt into one country for this season; no precise location is stored",
    )
    async def affiliate(
        i: discord.Interaction, country_name: str, season: str, public_on_map: bool = False
    ):
        await i.response.defer(ephemeral=True)
        c = pycountry.countries.lookup(country_name) if country_name else None
        try:
            if not c:
                raise RuleError("Unknown country.")
            async with Session() as db:
                await affiliate_country(db, i.guild_id, i.user.id, c.alpha_2, season, public_on_map)
            await reply(
                i,
                f"Affiliated with {c.name} for {season}. This is a fictional server game, not a political claim.",
            )
        except (RuleError, LookupError) as e:
            await reply(i, str(e))

    @country.command(name="score", description="Staff: set a crew's weekly influence inputs")
    async def score_country(
        i: discord.Interaction,
        crew_name: str,
        country_name: str,
        season: str,
        verified_work: float = 0.0,
        contributions: float = 0.0,
        events: float = 0.0,
        community: float = 0.0,
    ):
        if not staff(i):
            return await reply(i, "This command requires staff authority.")
        await i.response.defer(ephemeral=True)
        try:
            c = pycountry.countries.lookup(country_name)
        except LookupError:
            return await reply(i, "Unknown country.")
        async with Session() as db:
            crew_row = await db.scalar(
                select(ServerCrew).where(
                    ServerCrew.guild_id == i.guild_id,
                    func.lower(ServerCrew.name) == crew_name.casefold(),
                )
            )
            if not crew_row:
                return await reply(i, "Crew not found.")
            row = await db.scalar(
                select(CountryInfluence).where(
                    CountryInfluence.guild_id == i.guild_id,
                    CountryInfluence.season == season,
                    CountryInfluence.country_code == c.alpha_2,
                    CountryInfluence.crew_id == crew_row.id,
                )
            )
            if not row:
                row = CountryInfluence(
                    guild_id=i.guild_id, season=season, country_code=c.alpha_2, crew_id=crew_row.id
                )
                db.add(row)
            row.verified_work = verified_work
            row.contributions = contributions
            row.events = events
            row.community = community
            await db.commit()
        await reply(i, f"Influence inputs recorded for **{crew_row.name}** in {c.name}.")

    @country.command(
        name="close-week", description="Staff: resolve weekly fictional territory states"
    )
    async def close_week(i: discord.Interaction, season: str):
        if not staff(i):
            return await reply(i, "This command requires staff authority.")
        await i.response.defer()
        async with Session() as db:
            results = await resolve_territories(db, i.guild_id, season)
        await reply(
            i,
            f"Resolved {len(results)} country states for {season}. This remains a fictional server game.",
            False,
        )

    @tasks.loop(hours=6)
    async def roster_audit():
        for guild in bot.guilds:
            async with Session() as db:
                await weekly_maintenance(db, guild.id)

    @roster_audit.before_loop
    async def before_audit():
        await bot.wait_until_ready()

    bot.tree.add_command(crew)
    bot.tree.add_command(character)
    bot.tree.add_command(alliance)
    bot.tree.add_command(country)
    bot.tree.add_command(davy)
    bot.background_loops.append(roster_audit)
    return bot


def make_morgans() -> WorldBot:
    bot = WorldBot("Morgans")
    news = app_commands.Group(name="news", description="Public records and BIG NEWS")

    @bot.tree.command(name="lore", description="Look up anime-safe canonical crew knowledge")
    async def lore(i: discord.Interaction, crew_name: str):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            c = await db.scalar(
                select(CanonCrew).where(func.lower(CanonCrew.official_name) == crew_name.casefold())
            )
            chars = (
                (
                    await db.scalars(
                        select(CanonCharacter).where(
                            CanonCharacter.crew_id == c.id, CanonCharacter.spoiler_level == "anime"
                        )
                    )
                ).all()
                if c
                else []
            )
        await reply(
            i,
            (
                f"**{c.official_name}** — {c.canon_status}\nCaptain: {c.captain_name}\nShips: {', '.join(c.ships) or 'Unknown'}\nMembers: "
                + ", ".join(x.name for x in chars)
                + f"\nVerified: {c.verified_on} · Source: {c.canon_source}"
            )
            if c
            else "No canon record found.",
        )

    @news.command(name="latest", description="Read Morgans' latest published headlines")
    async def latest(i: discord.Interaction):
        await i.response.defer()
        async with Session() as db:
            rows = (
                await db.scalars(
                    select(Article)
                    .where(Article.guild_id == i.guild_id, Article.published)
                    .order_by(Article.published_at.desc())
                    .limit(5)
                )
            ).all()
        await reply(
            i,
            "🗞️ **BIG NEWS**\n" + "\n".join(f"• {x.headline}" for x in rows)
            if rows
            else "No published stories yet.",
            False,
        )

    @news.command(name="publish", description="Staff: review and publish a draft story")
    async def publish(i: discord.Interaction, article_id: int):
        if not staff(i):
            return await reply(i, "This command requires staff authority.")
        await i.response.defer()
        async with Session() as db:
            row = await db.get(Article, article_id)
            if not row or row.guild_id != i.guild_id:
                return await reply(i, "Draft not found.")
            row.published = True
            row.published_at = datetime.now(UTC)
            await db.commit()
        await reply(i, f"🗞️ **{row.headline}**\n{row.body}", False)

    bot.tree.add_command(news)
    return bot


def make_imu() -> WorldBot:
    bot = WorldBot("Imu")
    wg = app_commands.Group(name="government", description="Staff-only World Government actions")

    @wg.command(name="bounty", description="Issue a staff-reviewed bounty")
    async def bounty(i: discord.Interaction, member: discord.Member, amount: int, reason: str):
        if not staff(i):
            return await reply(i, "This command requires staff authority.")
        await i.response.defer()
        async with Session() as db:
            await issue_bounty(db, i.guild_id, member.id, amount, reason, i.user.id)
        await reply(i, f"☠️ New bounty for {member.mention}: **฿{amount:,}** — {reason}", False)

    @wg.command(name="emergency", description="Declare a limited, fair vulnerability window")
    async def emergency(i: discord.Interaction, crew_name: str, reason: str, hours: int = 72):
        if not staff(i):
            return await reply(i, "This command requires staff authority.")
        await i.response.defer()
        try:
            async with Session() as db:
                crew = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id,
                        func.lower(ServerCrew.name) == crew_name.casefold(),
                    )
                )
                if not crew:
                    raise RuleError("Crew not found.")
                await declare_emergency(db, i.guild_id, crew.id, reason, i.user.id, hours)
            await reply(
                i,
                f"⚖️ Limited Grand Line emergency declared for **{crew.name}** ({hours}h). Equal teams and staff review apply.",
                False,
            )
        except RuleError as e:
            await reply(i, str(e))

    bot.tree.add_command(wg)
    return bot


async def run_bots():
    pairs = [
        (make_chopper(), settings().chopper_token),
        (make_morgans(), settings().morgans_token),
        (make_imu(), settings().imu_token),
    ]
    enabled = [bot.start(token) for bot, token in pairs if token]
    if enabled:
        await asyncio.gather(*enabled)
