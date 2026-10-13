"""Bot personalities and shared Discord presentation helpers."""

from __future__ import annotations

import random

import discord

ACCENTS = {
    "chopper": 0xFF9EBB,
    "morgans": 0xE63946,
    "imu": 0x3B2A5D,
}

CHOPPER_LINES = [
    "I'm not happy about this, you know! ...okay maybe a little.",
    "As the crew's doctor, I prescribe more adventure!",
    "You did great! It's not like I'm proud of you or anything!",
    "That was scary, but you handled it!",
    "The sea is big, but so is your crew!",
]

MORGANS_LINES = [
    "BIG NEWS IS THE ONLY NEWS!",
    "The presses never stop, and neither does the Grand Line!",
    "Truth! Spectacle! Berries! MORGANS HAS IT ALL!",
    "This story will sell a million copies!",
    "Fly high, readers! The world is watching!",
]

IMU_LINES = [
    "The throne sees all.",
    "History will remember this. Or it will not be allowed to.",
    "The light of the throne touches even your little sea.",
    "Order is maintained. Be grateful.",
    "Some questions erase the one who asks them.",
]

FOOTERS = {
    "chopper": CHOPPER_LINES,
    "morgans": MORGANS_LINES,
    "imu": IMU_LINES,
}

CREW_COLORS = [
    "#E63946", "#F77F00", "#FCBF49", "#2A9D8F", "#457B9D",
    "#8B5CF6", "#D62828", "#06D6A0", "#118AB2", "#FF70A6",
]


def signoff(bot: str) -> str:
    return random.choice(FOOTERS[bot])


def embed(bot: str, title: str, description: str | None = None) -> discord.Embed:
    e = discord.Embed(title=title, description=description, colour=ACCENTS[bot])
    e.set_footer(text=signoff(bot))
    return e


def error(bot: str, message: str) -> discord.Embed:
    e = discord.Embed(title="⚓ That didn't work", description=message, colour=0x94A3B8)
    if bot == "chopper":
        e.set_footer(text="Chopper hid behind the mast. Try again!")
    elif bot == "morgans":
        e.set_footer(text="Morgans demands a rewrite!")
    else:
        e.set_footer(text="The throne is displeased.")
    return e
