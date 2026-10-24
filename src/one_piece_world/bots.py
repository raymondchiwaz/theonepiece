from __future__ import annotations

import asyncio
import traceback
from datetime import UTC, datetime

import discord
import pycountry
from discord import app_commands
from discord.ext import commands, tasks
from sqlalchemy import func, select

from .config import settings
from .db import Session
from .flavor import embed as bot_embed
from .flavor import error as error_embed
from .models import (
    Alliance,
    AllianceMember,
    Article,
    CanonCharacter,
    CanonCrew,
    CharacterAssignment,
    CrewMember,
    CrewState,
    ServerCrew,
)
from .services import (
    RuleError,
    accept_fight,
    affiliate_country,
    bounty_board,
    canon_crews,
    challenge,
    claim_crew,
    complete_fight,
    create_custom_crew,
    crew_members,
    crew_profile,
    declare_emergency,
    drop_pledge,
    expire_stale_challenges,
    issue_bounty,
    join_crew,
    keep_pledges,
    leaderboard,
    leave_crew,
    my_pledges,
    open_fights,
    poach_member,
    rally,
    resolve_due_fights,
    resolve_territories,
    sail,
    select_character,
    set_influence,
    take_pledge,
    weekly_maintenance,
)
from .voyage import COURSES, GAMES, ROUND_LINES, title

STATE_EMOJI = {
    CrewState.PROVISIONAL: "🐣 Provisional",
    CrewState.ACTIVE: "⚓ Active",
    CrewState.VULNERABLE: "🎯 Vulnerable",
    CrewState.RECOVERY: "🩹 Recovering",
    CrewState.DISBANDED: "💀 Disbanded",
}

COURSE_CHOICES = [
    app_commands.Choice(name="🌊 East Blue — safe, small haul", value="east_blue"),
    app_commands.Choice(name="🌀 Grand Line — 70% success, solid haul", value="grand_line"),
    app_commands.Choice(name="🔥 New World — 40% success, huge haul, rare jackpot", value="new_world"),
]

GAME_CHOICES = [
    app_commands.Choice(name="🍩 Donut Race", value="donut"),
    app_commands.Choice(name="🔴 Groggy Ring", value="groggy"),
    app_commands.Choice(name="⚔️ Combat (captains count double)", value="combat"),
]

STAKE_CHOICES = [
    app_commands.Choice(name="Berries — 50 BP pot, winner takes all", value="berries"),
    app_commands.Choice(name="Crew member — winner steals one sailor", value="crew_member"),
    app_commands.Choice(name="Bragging rights — pride only", value="bragging_rights"),
]

PRESENCES = {
    "chopper": lambda: discord.Activity(
        type=discord.ActivityType.watching, name="for new crewmates"
    ),
    "morgans": lambda: discord.Activity(
        type=discord.ActivityType.watching, name="the seas for BIG NEWS"
    ),
    "imu": lambda: discord.Game(name="on the Empty Throne"),
}


def guild_scope():
    return discord.Object(id=settings().discord_guild_id) if settings().discord_guild_id else None


async def send(i: discord.Interaction, embed: discord.Embed, ephemeral: bool = True):
    if interaction_response_done := i.response.is_done():
        await i.followup.send(embed=embed, ephemeral=ephemeral)
    else:
        await i.response.send_message(embed=embed, ephemeral=ephemeral)
    return interaction_response_done


async def fail(i: discord.Interaction, bot: str, e: Exception):
    await send(i, error_embed(bot, str(e)))


def staff(interaction: discord.Interaction) -> bool:
    member = interaction.user
    return bool(
        getattr(member, "guild_permissions", None) and member.guild_permissions.manage_guild
    ) or bool(
        settings().staff_role_id
        and any(r.id == settings().staff_role_id for r in getattr(member, "roles", []))
    )


class WorldBot(commands.Bot):
    def __init__(self, key: str, name: str):
        super().__init__(command_prefix="!", intents=discord.Intents(guilds=True, members=True))
        self.key = key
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
        await self.change_presence(activity=PRESENCES[self.key]())
        print(f"{self.world_name} ready as {self.user}")


# ---------------------------------------------------------------- autocompletes


async def ac_server_crews(interaction: discord.Interaction, current: str):
    async with Session() as db:
        names = (
            await db.scalars(
                select(ServerCrew.name)
                .where(ServerCrew.guild_id == interaction.guild_id)
                .order_by(ServerCrew.name)
            )
        ).all()
    cur = current.casefold()
    return [
        app_commands.Choice(name=n, value=n) for n in names if cur in n.casefold()
    ][:25]


async def ac_claimable_crews(interaction: discord.Interaction, current: str):
    async with Session() as db:
        pairs = await canon_crews(db, interaction.guild_id)
    cur = current.casefold()
    return [
        app_commands.Choice(name=c.official_name, value=c.official_name)
        for c, state in pairs
        if state == "available" and cur in c.official_name.casefold()
    ][:25]


async def ac_canon_crews(interaction: discord.Interaction, current: str):
    async with Session() as db:
        pairs = await canon_crews(db, interaction.guild_id)
    cur = current.casefold()
    return [
        app_commands.Choice(name=c.official_name, value=c.official_name)
        for c, _ in pairs
        if cur in c.official_name.casefold()
    ][:25]


async def ac_open_characters(interaction: discord.Interaction, current: str):
    async with Session() as db:
        member = await db.scalar(
            select(CrewMember).where(
                CrewMember.guild_id == interaction.guild_id,
                CrewMember.user_id == interaction.user.id,
                CrewMember.active,
            )
        )
        if not member:
            return []
        crew = await db.get(ServerCrew, member.crew_id)
        if not crew or not crew.canon_crew_id:
            return []
        rows = (
            await db.scalars(
                select(CanonCharacter).where(
                    CanonCharacter.crew_id == crew.canon_crew_id, CanonCharacter.selectable
                )
            )
        ).all()
        used = set(
            (
                await db.scalars(
                    select(CharacterAssignment.character_id).where(
                        CharacterAssignment.guild_id == interaction.guild_id,
                        CharacterAssignment.released_at.is_(None),
                    )
                )
            ).all()
        )
    cur = current.casefold()
    return [
        app_commands.Choice(name=f"{c.name} — {c.role}", value=c.name)
        for c in rows
        if c.id not in used and cur in c.name.casefold()
    ][:25]


# ------------------------------------------------------------------- Chopper


def make_chopper() -> WorldBot:
    bot = WorldBot("chopper", "Chopper")
    crew = app_commands.Group(name="crew", description="Crew life on the Grand Line")
    character = app_commands.Group(name="character", description="Pick your character")
    alliance = app_commands.Group(name="alliance", description="Pirate alliances")
    country = app_commands.Group(name="country", description="World map territory game")
    davy = app_commands.Group(name="davy", description="Davy Back Fights")
    pledge = app_commands.Group(name="pledge", description="Private boycott pledges — a pirate keeps their word")

    @crew.command(name="available", description="See which canon crews are still free")
    async def available(i: discord.Interaction, manga_spoilers: bool = False):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            rows = await canon_crews(db, i.guild_id, manga_spoilers and staff(i))
        lines, free = [], 0
        for c, state in rows:
            mark = "✅" if state == "available" else "⛔"
            free += state == "available"
            lines.append(f"{mark} **{c.official_name}**")
        body = "\n".join(lines)[:3800]
        e = bot_embed("chopper", f"🏴‍☠️ {free} crews still unclaimed", body)
        e.set_footer(text="Claim one with /crew claim — the sea won't wait!")
        await send(i, e)

    @crew.command(name="claim", description="Claim a canon crew and become its captain")
    @app_commands.autocomplete(crew_name=ac_claimable_crews)
    async def claim(i: discord.Interaction, crew_name: str):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                canon = await db.scalar(
                    select(CanonCrew).where(
                        func.lower(CanonCrew.official_name) == crew_name.casefold()
                    )
                )
                if not canon:
                    raise RuleError("Pick a crew from the list — /crew available shows them.")
                row = await claim_crew(db, i.guild_id, i.user.id, i.user.display_name, canon.id)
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
                f"crew-{row.name.lower().replace(' ', '-')[:70]}", overwrites=overwrites
            )
            await i.user.add_roles(role, reason="Crew captain")
            async with Session() as db:
                fresh = await db.get(ServerCrew, row.id)
                fresh.role_id, fresh.channel_id = role.id, channel.id
                await db.commit()
            e = bot_embed(
                "chopper",
                f"🏴 {row.name} — flag raised!",
                f"**{i.user.display_name}** takes the helm as captain!\n"
                f"Gather **{row.minimum_roster} crewmates within 7 days** to sail officially.\n"
                f"Win Davy Back Fights to rise from Rookie to Emperor.\n"
                f"Private deck: {channel.mention}",
            )
            if row.jolly_roger_url:
                e.set_thumbnail(url=row.jolly_roger_url)
            await send(i, e, ephemeral=False)
        except (RuleError, ValueError, discord.HTTPException) as e:
            await fail(i, "chopper", e)

    @crew.command(name="create", description="Found your own original crew")
    @app_commands.describe(
        roster_size="How many sailors your ship can carry (4–12)",
        emblem_url="Optional image URL for your Jolly Roger",
    )
    async def create(
        i: discord.Interaction,
        name: str,
        captain_name: str,
        description: str,
        roster_size: app_commands.Range[int, 4, 12] = 6,
        emblem_url: str | None = None,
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
                    roster_size,
                    emblem_url,
                )
            role = await i.guild.create_role(
                name=name, colour=discord.Colour.from_str(row.color)
            )
            await i.user.add_roles(role)
            overwrites = {
                i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            }
            channel = await i.guild.create_text_channel(
                f"crew-{name.lower().replace(' ', '-')[:70]}", overwrites=overwrites
            )
            async with Session() as db:
                fresh = await db.get(ServerCrew, row.id)
                fresh.role_id, fresh.channel_id = role.id, channel.id
                await db.commit()
            e = bot_embed(
                "chopper",
                f"✨ The **{row.name}** is launched!",
                f"Captain **{captain_name}** ({i.user.display_name}) at the wheel.\n"
                f"*{description}*\n\n"
                f"Recruit **{row.minimum_roster} crewmates within 7 days**. Deck: {channel.mention}",
            )
            if emblem_url:
                e.set_thumbnail(url=emblem_url)
            await send(i, e, ephemeral=False)
        except (RuleError, ValueError, discord.HTTPException) as e:
            await fail(i, "chopper", e)

    @crew.command(name="join", description="Sign aboard a crew")
    @app_commands.autocomplete(crew_name=ac_server_crews)
    async def join(i: discord.Interaction, crew_name: str):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                row = await join_crew(db, i.guild_id, i.user.id, i.user.display_name, crew_name)
            if row.role_id and (role := i.guild.get_role(row.role_id)):
                await i.user.add_roles(role)
            await send(i, bot_embed("chopper", f"⚓ Welcome aboard the **{row.name}**!"))
        except (RuleError, discord.HTTPException) as e:
            await fail(i, "chopper", e)

    @crew.command(name="leave", description="Step off your crew's deck")
    async def leave(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                name = await leave_crew(db, i.guild_id, i.user.id)
                row = await crew_profile(db, i.guild_id, name)
                role_id = row.role_id if row else None
            if role_id and (role := i.guild.get_role(role_id)):
                await i.user.remove_roles(role)
            await send(i, bot_embed("chopper", f"👋 You stepped off the **{name}**. The sea calls again!"))
        except RuleError as e:
            await fail(i, "chopper", e)

    @crew.command(name="profile", description="Show a crew's flag, roster and record")
    @app_commands.autocomplete(crew_name=ac_server_crews)
    async def profile(i: discord.Interaction, crew_name: str | None = None):
        await i.response.defer()
        async with Session() as db:
            if crew_name:
                row = await crew_profile(db, i.guild_id, crew_name)
            else:
                member = await db.scalar(
                    select(CrewMember).where(
                        CrewMember.guild_id == i.guild_id,
                        CrewMember.user_id == i.user.id,
                        CrewMember.active,
                    )
                )
                row = await db.get(ServerCrew, member.crew_id) if member else None
            if not row:
                return await fail(i, "chopper", RuleError("Crew not found — try /crew leaderboard."))
            members = await crew_members(db, row.id)
            count = len(members)
        e = bot_embed("chopper", f"🏴‍☠️ {row.name}")
        if row.jolly_roger_url:
            e.set_thumbnail(url=row.jolly_roger_url)
        e.add_field(name="Captain", value=row.captain_name, inline=True)
        e.add_field(name="State", value=STATE_EMOJI.get(row.state, row.state), inline=True)
        e.add_field(name="Level", value=row.level.replace("_", " ").title(), inline=True)
        e.add_field(name="Roster", value=f"{count}/{row.capacity}", inline=True)
        e.add_field(name="Record", value=f"🏆 {row.wins}W · 💀 {row.losses}L", inline=True)
        e.add_field(name="War chest", value=f"฿{row.weekly_bp:,}", inline=True)
        if row.description:
            e.description = f"*{row.description}*"
        names = ", ".join(m.display_name for m in members[:12]) or "—"
        if count > 12:
            names += f" …and {count - 12} more"
        e.add_field(name=f"Crew ({count})", value=names[:1024], inline=False)
        await send(i, e, ephemeral=False)

    @crew.command(name="leaderboard", description="Who rules these seas?")
    async def leaderboard_cmd(i: discord.Interaction):
        await i.response.defer()
        async with Session() as db:
            rows = await leaderboard(db, i.guild_id)
        medals = ["🥇", "🥈", "🥉"]
        lines = [
            f"{medals[n] if n < 3 else f'`#{n + 1}`'} **{c.name}** — ฿{c.weekly_bp:,} · {c.wins}W/{c.losses}L"
            for n, c in enumerate(rows)
        ]
        e = bot_embed(
            "chopper",
            "🏆 Crew leaderboard",
            "\n".join(lines) if lines else "No crews yet — be the first captain!",
        )
        await send(i, e, ephemeral=False)

    @crew.command(name="poach", description="Claim your Davy Back Fight prize: one sailor")
    async def poach(i: discord.Interaction, member: discord.Member):
        await i.response.defer()
        try:
            async with Session() as db:
                _, victim, _fight = await poach_member(db, i.guild_id, i.user.id, member.id)
                new_crew = await db.scalar(
                    select(ServerCrew).where(
                        ServerCrew.guild_id == i.guild_id,
                        ServerCrew.captain_user_id == i.user.id,
                    )
                )
            e = bot_embed(
                "chopper",
                "🩸 Davy Back stakes collected!",
                f"**{member.display_name}** is torn from the **{victim.name}** and now sails "
                f"with the **{new_crew.name}**! The sea shows no mercy.",
            )
            await send(i, e, ephemeral=False)
            if victim.role_id and (role := i.guild.get_role(victim.role_id)):
                await member.remove_roles(role, reason="Poached after Davy Back Fight")
            if new_crew.role_id and (role := i.guild.get_role(new_crew.role_id)):
                await member.add_roles(role, reason="Poached after Davy Back Fight")
        except RuleError as e:
            await fail(i, "chopper", e)

    @character.command(name="available", description="Open character slots in your crew")
    async def characters(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            member = await db.scalar(
                select(CrewMember).where(
                    CrewMember.guild_id == i.guild_id,
                    CrewMember.user_id == i.user.id,
                    CrewMember.active,
                )
            )
            crew = await db.get(ServerCrew, member.crew_id) if member else None
            if not crew:
                return await fail(i, "chopper", RuleError("Join a crew first with /crew join."))
            if not crew.canon_crew_id:
                return await send(
                    i,
                    bot_embed("chopper", "🎨 Original crew", "Your crew invents its own characters — use /character create."),
                )
            rows = (
                await db.scalars(
                    select(CanonCharacter).where(
                        CanonCharacter.crew_id == crew.canon_crew_id, CanonCharacter.selectable
                    )
                )
            ).all()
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
        lines = [
            f"{'✅' if c.id not in used else '🔒'} **{c.name}** — {c.role}" for c in rows
        ]
        await send(
            i,
            bot_embed("chopper", f"🎭 {crew.name} — open roles", "\n".join(lines) or "All slots taken!"),
        )

    @character.command(name="select", description="Claim an open canon character")
    @app_commands.autocomplete(name=ac_open_characters)
    async def choose(i: discord.Interaction, name: str):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                ch = await db.scalar(
                    select(CanonCharacter).where(
                        func.lower(CanonCharacter.name) == name.casefold()
                    )
                )
                if not ch:
                    raise RuleError("Pick a character from /character available.")
                await select_character(db, i.guild_id, i.user.id, ch.id)
            await send(
                i,
                bot_embed("chopper", f"🎭 You are now **{ch.name}**!", f"Role: **{ch.role}**. Play it proud!"),
            )
        except RuleError as e:
            await fail(i, "chopper", e)

    @character.command(name="create", description="Create your original character (custom crews)")
    async def create_character(i: discord.Interaction, name: str, position: str):
        await i.response.defer(ephemeral=True)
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
                return await fail(
                    i, "chopper", RuleError("Original characters belong to custom crews only.")
                )
            existing = await db.scalar(
                select(CharacterAssignment.id).where(
                    CharacterAssignment.guild_id == i.guild_id,
                    CharacterAssignment.user_id == i.user.id,
                    CharacterAssignment.released_at.is_(None),
                )
            )
            if existing:
                return await fail(i, "chopper", RuleError("You already have a primary character."))
            duplicate = await db.scalar(
                select(CharacterAssignment.id).where(
                    CharacterAssignment.guild_id == i.guild_id,
                    func.lower(CharacterAssignment.original_name) == name.casefold(),
                    CharacterAssignment.released_at.is_(None),
                )
            )
            if duplicate:
                return await fail(i, "chopper", RuleError("That name is already sailing these seas."))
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
        await send(
            i,
            bot_embed("chopper", f"🌟 **{name}** joins the story!", f"Position: **{position}**"),
        )

    @character.command(name="suggest", description="Chopper suggests a role for you")
    @app_commands.describe(interests="Comma separated: helpful, organiser, creative, competitive, research")
    async def suggest(i: discord.Interaction, interests: str):
        await i.response.defer(ephemeral=True)
        from .services import role_suggestions

        async with Session() as db:
            m = await db.scalar(
                select(CrewMember).where(
                    CrewMember.guild_id == i.guild_id, CrewMember.user_id == i.user.id
                )
            )
            score = m.contribution_score if m else 0
        picks = role_suggestions(interests.split(","), score)
        await send(
            i,
            bot_embed(
                "chopper",
                "🩺 Chopper's advice",
                "With your interests I'd try: **"
                + "** or **".join(picks)
                + "**. The final choice is yours!",
            ),
        )

    @alliance.command(name="propose", description="Propose an alliance (2–4 crews)")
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
                    raise RuleError("Only a captain can propose an alliance.")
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
                    raise RuleError("One of these crews already sails under an alliance flag.")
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
                invited_names = ", ".join(x.name for x in targets)
                await db.commit()
            e = bot_embed(
                "chopper",
                f"🤝 **{name}** — alliance proposed!",
                f"Invited: {invited_names}\nEvery captain must accept with `/alliance accept {row.id}`.",
            )
            await send(i, e, ephemeral=False)
        except RuleError as e:
            await fail(i, "chopper", e)

    @alliance.command(name="accept", description="Accept an alliance invitation (captains)")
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
            state = "⚔️ **ACTIVE** — allied crews sail together!" if row.status == "active" else "Still waiting on other captains…"
            await send(
                i,
                bot_embed("chopper", f"🤝 {own.name} signs the pact!", state),
                ephemeral=False,
            )
        except RuleError as e:
            await fail(i, "chopper", e)

    @davy.command(name="challenge", description="Challenge another crew to a Davy Back Fight")
    @app_commands.autocomplete(defender=ac_server_crews)
    @app_commands.choices(stake=STAKE_CHOICES)
    async def fight(i: discord.Interaction, defender: str, stake: app_commands.Choice[str]):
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
                if not a:
                    raise RuleError("Only captains can throw down the challenge.")
                if not b:
                    raise RuleError("Defender crew not found.")
                if a.id == b.id:
                    raise RuleError("You can't challenge your own ship… probably.")
                f = await challenge(db, i.guild_id, a.id, b.id, stake.value, i.channel_id)
            stake_text = {
                "berries": f"💰 **{f.pot} BP** escrowed per side — winner takes the pot!",
                "crew_member": "🩸 **CREW STAKES** — winner may poach one sailor (48h window)!",
                "bragging_rights": "🎺 Pure pride on the line.",
            }[f.stake]
            note = (
                "\n⚡ The defender is **vulnerable** — preparation starts now. Everyone `/davy rally`!"
                if f.mandatory
                else f"\n⏳ Defender's captain: `/davy accept {f.id}` within "
                f"{settings().challenge_expiry_hours}h or it lapses."
            )
            e = bot_embed(
                "chopper",
                f"⚔️ Davy Back Fight #{f.id}!",
                f"**{a.name}** vs **{b.name}**\n{stake_text}{note}",
            )
            await send(i, e, ephemeral=False)
        except RuleError as e:
            await fail(i, "chopper", e)

    @davy.command(name="board", description="See every fight now brewing")
    async def davy_board(i: discord.Interaction):
        await i.response.defer()
        async with Session() as db:
            rows = await open_fights(db, i.guild_id)
        lines = []
        for f, a, b in rows:
            if f.state == "pending":
                state = "🤝 awaiting accept"
            else:
                sailors = list((f.rally or {}).get("sailors", {}).values())
                state = (
                    f"⚔️ games <t:{int(f.prepare_until.timestamp())}:R> · rallied "
                    f"{sailors.count(f.challenger_id)}–{sailors.count(f.defender_id)}"
                    f" of {f.equalized_size}"
                )
            lines.append(
                f"**#{f.id}** {a} vs {b} — {state} · stake: {f.stake.replace('_', ' ')}"
            )
        e = bot_embed(
            "chopper", "⚔️ Fight board", "\n".join(lines) or "Quiet seas. No fights brewing."
        )
        await send(i, e, ephemeral=False)

    @davy.command(name="accept", description="Accept a challenge (defending captain)")
    async def accept(i: discord.Interaction, fight_id: int):
        await i.response.defer()
        try:
            async with Session() as db:
                row = await accept_fight(db, i.guild_id, fight_id, i.user.id)
                challenger = await db.get(ServerCrew, row.challenger_id)
            await send(
                i,
                bot_embed(
                    "chopper",
                    f"⚔️ Fight #{row.id} is ON!",
                    f"**{challenger.name}** vs your crew! Games begin "
                    f"<t:{int(row.prepare_until.timestamp())}:R>.\n"
                    "Both crews: `/davy rally` into 🍩 Donut Race, 🔴 Groggy Ring or ⚔️ Combat. "
                    "Where you stack your sailors decides the odds.",
                ),
                ephemeral=False,
            )
        except RuleError as e:
            await fail(i, "chopper", e)

    @davy.command(name="rally", description="Throw yourself into one of the three games")
    @app_commands.choices(game=GAME_CHOICES)
    async def rally_cmd(i: discord.Interaction, game: app_commands.Choice[str]):
        await i.response.defer()
        try:
            async with Session() as db:
                f, crew_row, strength = await rally(db, i.guild_id, i.user.id, game.value)
            power = (f.rally or {}).get("power", {}).get(str(crew_row.id), {})
            spread = " · ".join(f"{GAMES[g]} {power.get(g, 0)}" for g in GAMES)
            await send(
                i,
                bot_embed(
                    "chopper",
                    f"📣 {i.user.display_name} rallies for {GAMES[game.value]}!",
                    f"+{strength} for the **{crew_row.name}** in fight #{f.id}.\n{spread}",
                ),
                ephemeral=False,
            )
        except RuleError as e:
            await fail(i, "chopper", e)

    @davy.command(name="result", description="Staff: record the winner")
    async def result(i: discord.Interaction, fight_id: int, winner_crew: str):
        if not staff(i):
            return await fail(i, "chopper", RuleError("This command requires staff authority."))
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
            extra = (
                "\n🩸 The winner has **48 hours to /crew poach** a sailor!"
                if row.stake == "crew_member"
                else ""
            )
            await send(
                i,
                bot_embed("chopper", f"🏆 {winner.name} win fight #{row.id}!", extra),
                ephemeral=False,
            )
        except RuleError as e:
            await fail(i, "chopper", e)

    @bot.tree.command(name="sail", description="Set sail for the day — the further out, the bigger the risk")
    @app_commands.choices(course=COURSE_CHOICES)
    async def sail_cmd(i: discord.Interaction, course: app_commands.Choice[str]):
        await i.response.defer()
        try:
            async with Session() as db:
                report = await sail(
                    db,
                    i.guild_id,
                    i.user.id,
                    course.value,
                    avatar_url=str(i.user.display_avatar.replace(size=512, format="png")),
                )
        except RuleError as e:
            return await fail(i, "chopper", e)
        v = report.voyage
        heading = "💎 LEGENDARY HAUL!" if v.jackpot else "⛵ Smooth sailing!" if v.success else "🌪️ Rough seas!"
        e = bot_embed("chopper", f"{heading} {COURSES[v.course].label}", v.story)
        if v.success:
            e.add_field(name="Crew chest", value=f"+฿{v.chest:,} → **{report.crew.name}**", inline=True)
            e.add_field(name="Bounty", value=f"+฿{v.bounty:,}", inline=True)
        else:
            e.add_field(name="Haul", value="Nothing but stories. Try again tomorrow!", inline=True)
        e.add_field(
            name="Poster",
            value=f"฿{report.bounty:,} · {title(report.bounty)}",
            inline=True,
        )
        streak = f"🔥 {report.streak}-day streak"
        if v.multiplier > 1:
            streak += f" (×{v.multiplier:.1f})"
        e.add_field(name="Streak", value=streak, inline=True)
        if report.country_code and v.influence:
            e.add_field(name="Influence", value=f"+{v.influence} in {report.country_code}", inline=True)
        if report.new_title:
            e.add_field(
                name="🚨 New wanted poster!",
                value=f"The World Government now calls you **{report.new_title}**.",
                inline=False,
            )
        await send(i, e, ephemeral=False)

    @pledge.command(name="take", description="Make a private boycott pledge (only you see what it is)")
    @app_commands.describe(
        what="What you're boycotting — kept private, shown only to you",
        announce_milestones="Let Morgans celebrate your streak milestones (never names the target)",
    )
    async def pledge_take(i: discord.Interaction, what: str, announce_milestones: bool = False):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                row = await take_pledge(db, i.guild_id, i.user.id, what, announce_milestones)
        except RuleError as e:
            return await fail(i, "chopper", e)
        await send(
            i,
            bot_embed(
                "chopper",
                f"🤝 Pledge #{row.id} sworn",
                f"**{row.target}**\nRenew your word daily with `/pledge keep`. "
                "Each day kept earns bounty and crew contribution.",
            ),
        )

    @pledge.command(name="keep", description="Renew your word for today")
    async def pledge_keep(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                report = await keep_pledges(
                    db,
                    i.guild_id,
                    i.user.id,
                    i.user.display_name,
                    str(i.user.display_avatar.replace(size=512, format="png")),
                )
        except RuleError as e:
            return await fail(i, "chopper", e)
        body = (
            f"{report.kept} pledge{'s' if report.kept != 1 else ''} kept · "
            f"🔥 best streak **{report.best_streak} days**\n"
            f"Poster: ฿{report.bounty:,} · {title(report.bounty)}"
        )
        if report.milestones:
            body += f"\n🏅 Milestone reached: **{', '.join(map(str, report.milestones))} days**!"
        await send(i, bot_embed("chopper", "⚓ Your word holds", body))

    @pledge.command(name="list", description="See your own pledges (private)")
    async def pledge_list(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            rows = await my_pledges(db, i.guild_id, i.user.id)
        lines = [f"`#{p.id}` **{p.target}** — 🔥 {p.streak} · {p.days_kept} days kept" for p in rows]
        await send(
            i,
            bot_embed("chopper", "🤝 Your pledges", "\n".join(lines) or "No pledges yet — /pledge take."),
        )

    @pledge.command(name="drop", description="Release a pledge")
    async def pledge_drop(i: discord.Interaction, pledge_id: int):
        await i.response.defer(ephemeral=True)
        try:
            async with Session() as db:
                row = await drop_pledge(db, i.guild_id, i.user.id, pledge_id)
        except RuleError as e:
            return await fail(i, "chopper", e)
        await send(i, bot_embed("chopper", f"Pledge #{row.id} released", f"Kept for {row.days_kept} days."))

    @country.command(name="affiliate", description="Pick your country for the world map game")
    @app_commands.describe(public_on_map="Show an anonymous count for your country on the public map")
    async def affiliate(i: discord.Interaction, country_name: str, public_on_map: bool = False):
        await i.response.defer(ephemeral=True)
        try:
            c = pycountry.countries.lookup(country_name)
        except LookupError:
            return await fail(i, "chopper", RuleError("Unknown country — try an English name like 'Japan'."))
        try:
            async with Session() as db:
                await affiliate_country(db, i.guild_id, i.user.id, c.alpha_2, public_on_map)
            await send(
                i,
                bot_embed(
                    "chopper",
                    f"🗺️ {c.name} joins the game!",
                    f"You represent **{c.name}**. Fictional server game — never real politics.",
                ),
            )
        except RuleError as e:
            await fail(i, "chopper", e)

    @country.command(name="score", description="Staff: set a crew's influence in a country")
    @app_commands.autocomplete(crew_name=ac_server_crews)
    async def score_country(
        i: discord.Interaction, crew_name: str, country_name: str, influence: float
    ):
        if not staff(i):
            return await fail(i, "chopper", RuleError("This command requires staff authority."))
        await i.response.defer(ephemeral=True)
        try:
            c = pycountry.countries.lookup(country_name)
        except LookupError:
            return await fail(i, "chopper", RuleError("Unknown country."))
        async with Session() as db:
            crew_row = await db.scalar(
                select(ServerCrew).where(
                    ServerCrew.guild_id == i.guild_id,
                    func.lower(ServerCrew.name) == crew_name.casefold(),
                )
            )
            if not crew_row:
                return await fail(i, "chopper", RuleError("Crew not found."))
            await set_influence(db, i.guild_id, crew_row.id, c.alpha_2, influence)
        await send(
            i,
            bot_embed(
                "chopper",
                "📊 Influence recorded",
                f"**{crew_row.name}** → {c.emoji if hasattr(c, 'emoji') else ''} {c.name}: **{influence}**",
            ),
        )

    @country.command(name="close-week", description="Staff: resolve the weekly map")
    async def close_week(i: discord.Interaction):
        if not staff(i):
            return await fail(i, "chopper", RuleError("This command requires staff authority."))
        await i.response.defer()
        async with Session() as db:
            results = await resolve_territories(db, i.guild_id)
        marks = {"pirate_territory": "🏴‍☠️", "contested": "⚔️", "alliance_sphere": "🤝", "world_government": "🏛️"}
        lines = [f"{marks.get(s, '•')} `{code}` → {s.replace('_', ' ')}" for code, s, _ in results][:20]
        e = bot_embed(
            "chopper",
            "🗺️ Map resolved",
            "\n".join(lines) or "No influence recorded this week.",
        )
        await send(i, e, ephemeral=False)

    @tasks.loop(hours=6)
    async def roster_audit():
        for guild in bot.guilds:
            async with Session() as db:
                await weekly_maintenance(db, guild.id)

    @tasks.loop(minutes=5)
    async def fight_clock():
        try:
            async with Session() as db:
                lapsed = await expire_stale_challenges(db)
                played = await resolve_due_fights(db)
        except Exception:  # noqa: BLE001
            # An unhandled error would stop the loop for good; log and retry next tick.
            traceback.print_exc()
            return
        for f in lapsed:
            await announce(
                f.channel_id,
                bot_embed(
                    "chopper",
                    f"⌛ Challenge #{f.id} lapsed",
                    "Nobody answered. Any staked berries went back to both chests.",
                ),
            )
        for f, winner, loser in played:
            names = {winner.id: winner.name, loser.id: loser.name}
            e = bot_embed("chopper", f"🏆 DAVY BACK FIGHT #{f.id}: {winner.name} WIN!")
            for n, r in enumerate(f.rounds or [], 1):
                w = names[r["winner_id"]]
                other = loser.name if w == winner.name else winner.name
                x, y = r["power"]
                e.add_field(
                    name=f"Round {n} — {GAMES[r['game']]} ({x} vs {y} rallied)",
                    value=ROUND_LINES[r["game"]].format(w=f"**{w}**", l=other),
                    inline=False,
                )
            if f.stake == "crew_member":
                e.add_field(name="🩸 Stakes", value=f"{winner.name}'s captain may `/crew poach` one sailor for 48h.", inline=False)
            elif f.pot:
                e.add_field(name="💰 Pot", value=f"฿{f.pot * 2:,} to {winner.name}.", inline=False)
            await announce(f.channel_id, e)

    async def announce(channel_id: int | None, e: discord.Embed):
        channel = bot.get_channel(channel_id) if channel_id else None
        if channel:
            try:
                await channel.send(embed=e)
            except discord.HTTPException:
                pass

    for loop in (roster_audit, fight_clock):
        loop.before_loop(bot.wait_until_ready)

    for group in (crew, character, alliance, country, davy, pledge):
        bot.tree.add_command(group)
    bot.background_loops.extend([roster_audit, fight_clock])
    return bot


# ------------------------------------------------------------------- Morgans


def journal_embed() -> discord.Embed:
    e = discord.Embed(
        title="🗞️ THE WORLD ECONOMIC JOURNAL",
        colour=0xD4AF37,
    )
    e.set_author(name="BIG NEWS MORGENS ✍️")
    return e


def make_morgans() -> WorldBot:
    bot = WorldBot("morgans", "Morgans")
    news = app_commands.Group(name="news", description="Read and print the news")
    bounty = app_commands.Group(name="bounty", description="Wanted posters")

    @bot.tree.command(name="lore", description="Morgans' dossier on any canon crew")
    @app_commands.autocomplete(crew_name=ac_canon_crews)
    async def lore(i: discord.Interaction, crew_name: str):
        await i.response.defer(ephemeral=True)
        async with Session() as db:
            c = await db.scalar(
                select(CanonCrew).where(
                    func.lower(CanonCrew.official_name) == crew_name.casefold()
                )
            )
            chars = (
                (
                    await db.scalars(
                        select(CanonCharacter).where(
                            CanonCharacter.crew_id == c.id,
                            CanonCharacter.spoiler_level == "anime",
                        )
                    )
                ).all()
                if c
                else []
            )
        if not c:
            return await fail(i, "morgans", RuleError("No canon record found — check the spelling!"))
        e = bot_embed("morgans", f"📰 DOSSIER: {c.official_name}")
        if c.jolly_roger_url:
            e.set_thumbnail(url=c.jolly_roger_url)
        e.add_field(name="🧭 Captain", value=c.captain_name or "Unknown", inline=True)
        e.add_field(name="🚢 Ship(s)", value=", ".join(c.ships) or "Unknown", inline=True)
        e.add_field(name="📜 Status", value=c.canon_status.title(), inline=True)
        members = ", ".join(x.name for x in chars) or "No named members on record"
        e.add_field(name="👥 Known members", value=members[:1024], inline=False)
        e.set_footer(text=f"Verified {c.verified_on} · {c.canon_source}")
        await send(i, e)

    @news.command(name="latest", description="Read Morgans' latest front page")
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
        if not rows:
            return await send(
                i,
                bot_embed("morgans", "🗞️ Empty presses", "No stories published yet — the world waits!"),
                ephemeral=False,
            )
        e = journal_embed()
        category_emoji = {
            "davy_back": "⚔️",
            "territory": "🗺️",
            "crew": "🏴‍☠️",
            "bounty": "☠️",
            "pledge": "🤝",
        }
        for n, x in enumerate(rows, 1):
            emoji = category_emoji.get(x.category, "📌")
            e.add_field(
                name=f"{emoji} {x.headline}"[:256],
                value=(x.body[:300] + ("…" if len(x.body) > 300 else "")) or "—",
                inline=False,
            )
        await send(i, e, ephemeral=False)

    @news.command(name="publish", description="Staff: print a draft story")
    async def publish(i: discord.Interaction, article_id: int):
        if not staff(i):
            return await fail(i, "morgans", RuleError("This command requires staff authority."))
        await i.response.defer()
        async with Session() as db:
            row = await db.get(Article, article_id)
            if not row or row.guild_id != i.guild_id:
                return await fail(i, "morgans", RuleError("Draft not found."))
            row.published = True
            row.published_at = datetime.now(UTC)
            await db.commit()
        e = discord.Embed(title=f"🚨 {row.headline}"[:256], description=row.body, colour=0xE63946)
        e.set_author(name="EXTRA! EXTRA! — BIG NEWS MORGENS")
        e.set_footer(text=f"Printed by {i.user.display_name} · read more at {settings().public_base_url}")
        e.timestamp = row.published_at
        await send(i, e, ephemeral=False)

    @bounty.command(name="board", description="The current wanted list")
    async def bounty_board_cmd(i: discord.Interaction):
        await i.response.defer()
        async with Session() as db:
            rows = await bounty_board(db, i.guild_id)
        medals = ["🥇", "🥈", "🥉"]
        lines = [
            f"{medals[n] if n < 3 else f'`#{n + 1}`'} **฿{b.amount:,}** — {b.member_name}\n"
            f"> *{b.reason}*"
            for n, b in enumerate(rows)
        ]
        e = bot_embed(
            "morgans",
            "☠️ WANTED — DEAD OR ALIVE",
            "\n".join(lines) if lines else "No bounties posted. Suspiciously peaceful…",
        )
        e.colour = 0xD4AF37
        await send(i, e, ephemeral=False)

    for group in (news, bounty):
        bot.tree.add_command(group)
    return bot


# ----------------------------------------------------------------------- Imu


def make_imu() -> WorldBot:
    bot = WorldBot("imu", "Imu")
    wg = app_commands.Group(name="government", description="Staff-only World Government actions")

    @wg.command(name="bounty", description="Post a wanted poster")
    async def bounty(i: discord.Interaction, member: discord.Member, amount: int, reason: str):
        if not staff(i):
            return await fail(i, "imu", RuleError("This command requires staff authority."))
        await i.response.defer()
        async with Session() as db:
            poster_face = str(member.display_avatar.replace(size=512, format="png"))
            await issue_bounty(
                db, i.guild_id, member.id, member.display_name, amount, reason, i.user.id,
                avatar_url=poster_face,
            )
        e = discord.Embed(
            title="☠️ WANTED — DEAD OR ALIVE", colour=0xD4AF37,
            description=f"**{member.mention}**\n\n**฿{amount:,}**\n\n*{reason}*",
        )
        e.set_author(name="WORLD GOVERNMENT DECREE")
        e.set_footer(text="Claimed by the World Economic Journal · /bounty board")
        await send(i, e, ephemeral=False)

    @wg.command(name="emergency", description="Declare a limited vulnerability window")
    @app_commands.autocomplete(crew_name=ac_server_crews)
    async def emergency(
        i: discord.Interaction,
        crew_name: str,
        reason: str,
        hours: app_commands.Range[int, 24, 168] = 72,
    ):
        if not staff(i):
            return await fail(i, "imu", RuleError("This command requires staff authority."))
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
            e = bot_embed(
                "imu",
                "🌑 A shadow falls…",
                f"**{crew.name}** is declared **vulnerable for {hours}h**.\n> *{reason}*\n\n"
                "Equal teams. One defence per fortnight. The throne watches.",
            )
            await send(i, e, ephemeral=False)
        except RuleError as e:
            await fail(i, "imu", e)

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
