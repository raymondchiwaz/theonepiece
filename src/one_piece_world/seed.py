import argparse
import asyncio
import json
from datetime import date
from pathlib import Path

from sqlalchemy import or_, select

from .db import Session, init_db
from .models import CanonCharacter, CanonCrew


async def import_file(path: Path):
    data = json.loads(path.read_text())
    async with Session() as db:
        for item in data["crews"]:
            members = item.pop("members", [])
            slug = item["slug"]
            wiki_page_id = item.get("wiki_page_id")
            identity = CanonCrew.slug == slug
            if wiki_page_id:
                identity = or_(identity, CanonCrew.wiki_page_id == wiki_page_id)
            crew = await db.scalar(select(CanonCrew).where(identity))
            values = {**item, "verified_on": date.fromisoformat(item["verified_on"])}
            if crew:
                for key, value in values.items():
                    current = getattr(crew, key)
                    if wiki_page_id:
                        if value in (None, "", [], {}) and current not in (None, "", [], {}):
                            continue
                        if key == "named_count" and value == 0 and current > 0:
                            continue
                        if key == "unnamed_confirmed" and value is False and current is True:
                            continue
                        if key == "canon_status" and value == "unknown" and current != "unknown":
                            continue
                        if (
                            key == "spoiler_level"
                            and value == "manga"
                            and crew.spoiler_level == "anime"
                            and not values.get("anime_debut")
                        ):
                            continue
                    setattr(crew, key, value)
            else:
                crew = CanonCrew(**values)
                db.add(crew)
                await db.flush()
            for member in members:
                row = await db.scalar(
                    select(CanonCharacter).where(
                        CanonCharacter.crew_id == crew.id, CanonCharacter.name == member["name"]
                    )
                )
                if row:
                    for key, value in member.items():
                        setattr(row, key, value)
                else:
                    db.add(CanonCharacter(crew_id=crew.id, **member))
        await db.commit()


async def run(path: Path):
    await init_db()
    await import_file(path)


def main():
    p = argparse.ArgumentParser(description="Idempotently import a Morgans canon JSON export")
    p.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(__file__).with_name("data") / "canon_anime_safe.json",
    )
    a = p.parse_args()
    asyncio.run(run(a.path))


if __name__ == "__main__":
    main()
