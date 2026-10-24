# One Piece World bots

A connected Discord world with three authorities:

- **Morgans** owns structured canon knowledge and publishes privacy-filtered news/map records.
- **Chopper** owns crew claims, playable characters, alliances, territory participation and Davy Back matchmaking.
- **Imu** alone issues bounties and limited World Government actions.

The public territory feature is explicitly a **fictional community game**. It stores an opted-in country code, never GPS coordinates or a precise location.

## Quick start

1. Install Python 3.12+ and run `python -m venv .venv && .venv/bin/pip install -e '.[dev]'`.
2. Copy `.env.example` to `.env` and add three Discord application tokens.
3. In each Discord application, enable the Server Members intent. Invite each bot with `bot` and `applications.commands`; Chopper also needs Manage Roles and Manage Channels.
4. Seed canon records with `.venv/bin/seed-canon`.
5. Start everything with `.venv/bin/one-piece-world`. The newspaper is at `http://localhost:8000`.

SQLite is the zero-setup default. For PostgreSQL, set `DATABASE_URL=postgresql+asyncpg://...` or use `podman compose up --build`.

## React map frontend

The newspaper UI is a React/Vite application in `frontend/`. It uses a vendored MapCN-compatible component built on MapLibre GL for the interactive territory map. Build it before running the Python app locally:

```bash
cd frontend
npm install
npm run build
cd ..
.venv/bin/one-piece-world
```

The container build performs the frontend build automatically. The public API remains on the same origin, so the browser needs no separate configuration.

The site is a read-only newspaper of the game. It has the territory map, Morgans' dispatches, crew standings, the Davy Back arena (live fights with rally counts and countdowns, plus round-by-round results), the Most Wanted wall with bounty titles, and a how-to-play guide. Everything on it is written by play in Discord, and there is no write endpoint. If `DISCORD_GUILD_ID` is set, visitors land straight on that server's edition. Public endpoints are `/api/config`, `/api/world`, `/api/territories`, `/api/news` and `/api/bounties`. They return aggregates only: no user IDs, no rally strategy, and nothing about pledges.

## DeepSeek configuration

Set these values in `.env` when you are ready to enable AI-assisted features:

```bash
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
```

The credentials are configured but deliberately not used for any bot action yet; the current bots continue to use structured canon data and rule-based workflows.

## Commands

Chopper:

- `/sail` — your daily voyage (East Blue / Grand Line / New World)
- `/crew available`, `/crew claim`, `/crew create`, `/crew join`, `/crew leave`
- `/crew profile`, `/crew leaderboard`, `/crew poach`
- `/character available`, `/character select`, `/character create`, `/character suggest`
- `/alliance propose`, `/alliance accept`
- `/davy challenge`, `/davy accept`, `/davy rally`, `/davy board`, `/davy result` (result is a staff override)
- `/pledge take`, `/pledge keep`, `/pledge list`, `/pledge drop`
- `/country affiliate`, `/country score`, `/country close-week` (scoring/closure are staff-only)

Morgans:

- `/lore`
- `/news latest`, `/news publish` (publishing is staff-only)
- `/bounty board`

Imu (staff only):

- `/government bounty`
- `/government emergency`

## How to play

The whole game runs on one daily verb — **`/sail`** — and everything else grows from it.

1. **Raise a flag.** `/crew claim` a canon crew or `/crew create` your own. Every crew starts as a Rookie; levels are *earned*: 3 Davy Back wins → Grand Line (8 slots), 8 → Supernova (10), 15 → Emperor (12).
2. **Set sail every day.** Pick your risk:
   - 🌊 *East Blue* — always succeeds, small haul.
   - 🌀 *Grand Line* — 70% success, solid haul.
   - 🔥 *New World* — 40% success, huge haul, 5% chance of a legendary jackpot.

   A good voyage fills your crew's chest (berries), raises **your** bounty, and adds influence for your crew in your `/country affiliate` country. Sailing on consecutive days builds a streak worth up to ×1.5.
3. **Climb the posters.** Bounties are earned by deeds: Cabin Boy → Rookie (฿10M) → Notorious (฿50M) → Supernova (฿100M) → Warlord-class (฿500M) → Emperor-class (฿1B). Each new title gets a Morgans front page, and your poster's caption is your latest exploit. Imu can still decree a bounty outright.
4. **Fight Davy Back style.** `/davy challenge` with a stake (*Berries*: 50 BP escrowed per side · *Crew member*: winner may `/crew poach` one sailor for 48h · *Bragging rights*). Once accepted, both crews have 24h to **`/davy rally`** into 🍩 Donut Race, 🔴 Groggy Ring or ⚔️ Combat (captains count double in Combat). Each side fields at most as many sailors as the smaller roster. When the clock runs out Chopper plays best-of-three: each round is weighted by how much each crew stacked on that game, so stacking matters but upsets still happen. The play-by-play posts in the channel the challenge came from. Winners' rallied sailors get +฿20M on their posters; the losing side's get +฿5M for fighting.
5. **Keep your word.** `/pledge take` records a personal boycott pledge. What you pledge is **private**: only you see it, through ephemeral replies and `/pledge list`. It is never published, aggregated or exposed by the API. `/pledge keep` renews your word once a day for a flat +฿2M and +1 contribution (the same however many pledges you hold, up to 5). If you opt in, Morgans celebrates 7/30/100-day streaks without naming the target.
6. **Rule the seas.** Chests and wins show on `/crew leaderboard`; every claim, fight, poach, promotion, jackpot and new poster is printed by Morgans automatically.

Unanswered challenges lapse after 48h and refund the stakes. Undermanned or inactive crews become *vulnerable*: anyone can challenge them without acceptance (once per fortnight). Losers get 3 days of recovery protection.

## Canon data

`src/one_piece_world/data/canon_anime_safe.json` contains the detailed, hand-verified starter records. `src/one_piece_world/data/wiki_crews.json` is the complete current One Piece Wiki Crew Box snapshot: 145 crew pages, split into 82 canon and 63 non-canon records. Normal claims expose only anime-safe canon crews.

Refresh the snapshot and database with:

```bash
.venv/bin/sync-one-piece-wiki
```

The sync uses the Wiki's `Template:Crew Box` transclusions because its flat Pirate Crews category omits valid crews such as the Kuja Pirates. It follows API continuation, retries transient failures, extracts page IDs, source URLs, captains, ships, Jolly Rogers and debuts, and classifies continuity from each page's categories. Wiki records never erase richer locally verified fields with empty values.

Morgans never depends on model memory: `seed-canon [path]` idempotently updates structured crew and character records. Every imported crew includes its source and verification date; spoiler-tagged records stay hidden from normal lookups.

Do not scrape or republish copyrighted wiki text or images. Store short factual fields and source links, using image URLs only where you have permission.

## Scheduled operations

Run `weekly_maintenance(session, guild_id)` after roster scoring and `resolve_territories(session, guild_id)` after the weekly contribution cutoff. They enforce the seven-day understaffing window, two-week inactivity window, influence weights, representation eligibility, and territory threshold. In production, call them from your existing scheduler/worker and publish reviewed `Article` rows after each result.

## Safety invariants

- Canon characters are unique per guild and restricted to their claimed canon crew.
- Captain slots are assigned at claim time; senior slots can require contribution points.
- Canon names are unique and custom names are rejected at 82% similarity.
- Berry stakes are escrowed transactionally and refunded if a challenge lapses; losers get 3 days of protection and vulnerable crews defend at most once per fortnight.
- Boycott pledge targets are visible only to the member who made them; rewards never depend on the target.
- Poaching is limited to one sailor per crew_member fight, within 48 hours, never a captain.
- Recruitment rights never transfer a Discord member automatically — poaching moves the row, the sailor keeps their voice.
- Government emergencies are limited to 24–168 hours and record fair terms.
- Public APIs return only aggregate opted-in representative counts—not user IDs.

Existing SQLite databases auto-migrate on startup: new columns are added, and the territory tables are rebuilt only if an older shape is missing a column. Map data survives restarts.

The schema also includes membership history, rounds/stakes, alliance history, contributions, territory history, consent, articles and government actions so the MVP can grow without replacing its data model.
