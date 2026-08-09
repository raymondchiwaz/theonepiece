"""Import factual pirate-crew records from the One Piece Wiki MediaWiki API."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .db import init_db
from .seed import import_file

API = "https://onepiece.fandom.com/api.php"
WIKI = "https://onepiece.fandom.com/wiki/"
USER_AGENT = "MorgansWorldBot/0.1 (community canon catalogue; factual metadata only)"


def api(**params):
    params.update(action=params.get("action", "query"), format="json", formatversion=2)
    request = Request(f"{API}?{urlencode(params)}", headers={"User-Agent": USER_AGENT})
    error = None
    for attempt in range(4):
        try:
            with urlopen(request, timeout=120) as response:
                return json.load(response)
        except (OSError, TimeoutError, json.JSONDecodeError) as exc:
            error = exc
            time.sleep(2**attempt)
    raise RuntimeError(f"One Piece Wiki API failed after four attempts: {error}") from error


def embedded_pages(template: str):
    continuation = None
    while True:
        params = {
            "list": "embeddedin",
            "eititle": template,
            "eilimit": "max",
            "einamespace": 0,
        }
        if continuation:
            params["eicontinue"] = continuation
        payload = api(**params)
        yield from payload["query"]["embeddedin"]
        continuation = payload.get("continue", {}).get("eicontinue")
        if not continuation:
            break


def fetch_wikitext(page_ids: list[int]):
    records = {}
    for start in range(0, len(page_ids), 10):
        batch = page_ids[start : start + 10]
        payload = api(
            prop="revisions|info|categories",
            pageids="|".join(map(str, batch)),
            rvprop="content",
            rvslots="main",
            inprop="url",
            cllimit="max",
        )
        for page in payload["query"]["pages"]:
            revision = page.get("revisions", [{}])[0]
            text = revision.get("slots", {}).get("main", {}).get("content", "")
            categories = [row["title"] for row in page.get("categories", [])]
            records[page["pageid"]] = (page["title"], page.get("fullurl"), text, categories)
        time.sleep(0.05)
    return records


def crew_box(text: str):
    start = re.search(r"\{\{Crew Box\b", text, flags=re.IGNORECASE)
    if not start:
        return {}
    # Crew Box fields end at the first top-level closing braces in Wiki pages.
    block = text[start.start() :]
    end = re.search(r"^\}\}\s*$", block, flags=re.MULTILINE)
    if end:
        block = block[: end.start()]
    fields = {}
    pattern = re.compile(
        r"^\|\s*([a-zA-Z0-9_]+)\s*=\s*(.*?)(?=^\|\s*[a-zA-Z0-9_]+\s*=|\Z)", re.MULTILINE | re.DOTALL
    )
    for key, value in pattern.findall(block):
        fields[key.casefold()] = value.strip()
    return fields


def links(value: str):
    results = []
    for target, label in re.findall(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]", value):
        target = target.strip()
        if re.match(r"^(Chapter|Episode|SBS|File|Category):?", target, flags=re.IGNORECASE):
            continue
        name = re.sub(r"<[^>]+>|'{2,}", "", label or target).strip()
        if name and name not in results:
            results.append(name)
    return results


def plain(value: str):
    names = links(value)
    if names:
        return names[0]
    value = re.sub(r"\{\{.*?\}\}|<[^>]+>|'{2,}", "", value, flags=re.DOTALL)
    return re.sub(r"\s+", " ", value).strip(" ;,") or None


def slugify(title: str):
    return re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")


def make_record(
    page_id: int, title: str, url: str | None, text: str, *, continuity: str, former: bool
):
    box = crew_box(text)
    first = box.get("first", "")
    chapters = re.findall(r"\[\[Chapter\s+(\d+)", first, flags=re.IGNORECASE)
    episodes = re.findall(r"\[\[Episode\s+(\d+)", first, flags=re.IGNORECASE)
    captain_field = box.get("captain") or box.get("extra1", "")
    captain_names = links(captain_field)
    ships = links(box.get("ship", ""))
    jolly_match = re.search(
        r"(?:\[\[File:)?([^|\]\n]+\.(?:png|jpe?g|gif))", box.get("jroger", ""), re.IGNORECASE
    )
    return {
        "wiki_page_id": page_id,
        "wiki_url": url or f"{WIKI}{quote(title.replace(' ', '_'))}",
        "continuity": continuity,
        "slug": slugify(title),
        "official_name": title,
        "former_names": [],
        "captain_name": captain_names[0] if captain_names else plain(captain_field),
        "ships": ships,
        "jolly_roger_url": (
            f"{WIKI}Special:Redirect/file/{quote(jolly_match.group(1).strip())}"
            if jolly_match
            else None
        ),
        "alliances": [],
        "former_alliances": [],
        "territories": [],
        "bases": [],
        "canon_status": "former" if former else "unknown",
        "anime_debut": f"Episode {episodes[0]}" if episodes else None,
        "manga_debut": f"Chapter {chapters[0]}" if chapters else None,
        "divisions": [],
        "subordinate_crews": [],
        "named_count": 0,
        "unnamed_confirmed": False,
        "estimated_size": None,
        "canon_source": url or f"{WIKI}{quote(title.replace(' ', '_'))}",
        "verified_on": datetime.now(UTC).date().isoformat(),
        "spoiler_level": "anime" if episodes or continuity != "canon" else "manga",
        "members": [],
    }


def collect():
    # Crew Box transclusion is more complete than the Wiki category tree. For example, Kuja
    # Pirates and Usopp Pirates use Crew Box but are not direct Pirate Crews category members.
    all_pages = {
        page["pageid"]: page["title"]
        for page in embedded_pages("Template:Crew Box")
        if "/" not in page["title"]
    }
    source = fetch_wikitext(sorted(all_pages))
    crews = []
    categories_seen = set()
    for page_id, title in sorted(all_pages.items(), key=lambda item: item[1].casefold()):
        resolved_title, url, text, categories = source[page_id]
        categories_seen.update(categories)
        continuity = (
            "non_canon"
            if any("non-canon" in category.casefold() for category in categories)
            else "canon"
        )
        former = any("former pirate crews" in category.casefold() for category in categories)
        crews.append(
            make_record(
                page_id,
                resolved_title,
                url,
                text,
                continuity=continuity,
                former=former,
            )
        )
    return {
        "schema_version": 1,
        "scope": "One Piece Wiki Crew Box snapshot; canon and non-canon tagged separately",
        "source": f"{WIKI}Category:Pirate_Crews",
        "verified_at": datetime.now(UTC).isoformat(),
        "category_count": len(categories_seen),
        "crews": crews,
    }


async def sync(output: Path, import_database: bool):
    data = await asyncio.to_thread(collect)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    if import_database:
        await init_db()
        await import_file(output)
    canon = sum(row["continuity"] == "canon" for row in data["crews"])
    non_canon = len(data["crews"]) - canon
    print(f"Synced {len(data['crews'])} crews ({canon} canon, {non_canon} non-canon) to {output}")


def main():
    parser = argparse.ArgumentParser(
        description="Sync Morgans' pirate crews from the One Piece Wiki"
    )
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).with_name("data") / "wiki_crews.json"
    )
    parser.add_argument(
        "--no-import",
        action="store_true",
        help="write the JSON snapshot without updating the database",
    )
    args = parser.parse_args()
    asyncio.run(sync(args.output, not args.no_import))


if __name__ == "__main__":
    main()
