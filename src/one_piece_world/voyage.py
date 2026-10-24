"""Voyages and Davy Back games: the dice behind the daily loop. Pure and seedable."""

from __future__ import annotations

import random
from dataclasses import dataclass

MILLION = 1_000_000


@dataclass(frozen=True)
class Course:
    label: str
    odds: float
    chest: tuple[int, int]
    bounty: tuple[int, int]
    influence: int
    wins: tuple[str, ...]
    mishaps: tuple[str, ...] = ()
    jackpot_odds: float = 0.0


COURSES = {
    "east_blue": Course(
        "🌊 East Blue",
        1.0,
        (20, 40),
        (1 * MILLION, 3 * MILLION),
        5,
        (
            "{name} helped a village run off a fishman gang and was paid in tangerines… and berries.",
            "{name} beat a Marine captain at arm wrestling outside Loguetown.",
            "{name} landed a giant sea bream. The Baratie paid handsomely.",
            "{name} busted a fake-pirate racket in Syrup Village. Nobody's lying this time.",
            "{name} escorted a merchant ship past Arlong Park's ruins without a scratch.",
        ),
    ),
    "grand_line": Course(
        "🌀 Grand Line",
        0.7,
        (40, 90),
        (4 * MILLION, 10 * MILLION),
        10,
        (
            "{name} rode a Knock Up Stream and came down with sky-island gold.",
            "{name} won the Long Ring Long Land race on a borrowed horse-giraffe.",
            "{name} out-drank a Water 7 shipwright and walked off with his savings.",
            "{name} survived a night on Thriller Bark and pocketed a ghost's treasure.",
            "{name} sold a Log Pose to a lost Marine at triple the price.",
        ),
        (
            "{name}'s Log Pose pointed straight into a Sea King's mouth. Retreat!",
            "{name} spent the whole day lost in the Florian Triangle fog.",
            "{name} got caught in a Drum Island blizzard. Chopper prescribes rest.",
            "{name}'s ship was mistaken for a buffet by a flock of South Birds.",
        ),
    ),
    "new_world": Course(
        "🔥 New World",
        0.4,
        (100, 200),
        (15 * MILLION, 40 * MILLION),
        20,
        (
            "{name} slipped past an Admiral's patrol and hit a treasure fleet on the way out.",
            "{name} raided a candy convoy bound for Totland. Sweet, sweet berries.",
            "{name} dodged a Beast Pirates hunting party and looted the Wano coast.",
            "{name} fought through Dressrosa's colosseum and walked out with the prize.",
        ),
        (
            "{name} met an Emperor's flagship. Didn't stay to chat.",
            "{name}'s ship was flattened by Conqueror's Haki from three islands away.",
            "{name} took a wrong turn into Punk Hazard's frozen half. Thawing…",
            "{name} sailed straight into a Buster Call drill. Lucky to be alive.",
            "{name} lost the whole haul to a pickpocket on Fishman Island.",
        ),
        jackpot_odds=0.05,
    ),
}

JACKPOTS = (
    "{name} found a Devil Fruit, panicked, and sold it to a broker for a fortune!",
    "{name} turned up a Poneglyph rubbing someone would kill for. Morgans paid very well.",
)
JACKPOT_CHEST = 500
JACKPOT_BOUNTY = 100 * MILLION

TITLES = (
    (0, "Cabin Boy"),
    (10 * MILLION, "Rookie"),
    (50 * MILLION, "Notorious"),
    (100 * MILLION, "Supernova"),
    (500 * MILLION, "Warlord-class"),
    (1_000 * MILLION, "Emperor-class"),
)


@dataclass(frozen=True)
class Voyage:
    course: str
    success: bool
    jackpot: bool
    story: str
    chest: int
    bounty: int
    influence: int
    multiplier: float


def streak_multiplier(streak: int) -> float:
    return 1 + 0.1 * min(max(streak - 1, 0), 5)


def title(amount: int) -> str:
    return [name for floor, name in TITLES if amount >= floor][-1]


def roll_voyage(
    course: str, sailor: str, streak: int = 1, rng: random.Random | None = None
) -> Voyage:
    rng = rng or random.Random()
    c = COURSES[course]
    boost = streak_multiplier(streak)
    if c.jackpot_odds and rng.random() < c.jackpot_odds:
        return Voyage(
            course,
            True,
            True,
            rng.choice(JACKPOTS).format(name=sailor),
            round(JACKPOT_CHEST * boost),
            round(JACKPOT_BOUNTY * boost),
            c.influence * 2,
            boost,
        )
    if rng.random() >= c.odds:
        return Voyage(course, False, False, rng.choice(c.mishaps).format(name=sailor), 0, 0, 0, boost)
    return Voyage(
        course,
        True,
        False,
        rng.choice(c.wins).format(name=sailor),
        round(rng.randint(*c.chest) * boost),
        round(rng.randint(*c.bounty) * boost),
        c.influence,
        boost,
    )


# ------------------------------------------------------------------ Davy Back

GAMES = {
    "donut": "🍩 Donut Race",
    "groggy": "🔴 Groggy Ring",
    "combat": "⚔️ Combat",
}

ROUND_LINES = {
    "donut": "{w} out-sailed {l} through the reef and crossed the line first.",
    "groggy": "{w} carried the ball through {l}'s goal post in a pile of bodies.",
    "combat": "{w}'s champion left {l}'s champion face-down in the sand.",
}


def play_rounds(
    power: dict[str, dict[str, int]], a: int, b: int, rng: random.Random | None = None
) -> tuple[int, list[dict]]:
    """Best of three. Each round is a weighted coin: rallied power tilts it, never fixes it."""
    rng = rng or random.Random()
    pa, pb = power.get(str(a), {}), power.get(str(b), {})
    score = {a: 0, b: 0}
    rounds = []
    for game in GAMES:
        if max(score.values()) == 2:
            break
        x, y = pa.get(game, 0), pb.get(game, 0)
        winner = a if rng.random() < (x + 1) / (x + y + 2) else b
        score[winner] += 1
        rounds.append({"game": game, "winner_id": winner, "power": [x, y]})
    return max(score, key=score.get), rounds
