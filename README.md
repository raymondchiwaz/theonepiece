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

The container build performs the frontend build automatically. The public API remains on the same origin, so the browser can call `/api/news` and `/api/territories` without separate configuration.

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

- `/crew available`, `/crew claim`, `/crew create`, `/crew join`, `/crew leave`
- `/crew profile`, `/crew leaderboard`, `/crew poach`
- `/character available`, `/character select`, `/character create`, `/character suggest`
- `/alliance propose`, `/alliance accept`
- `/davy challenge`, `/davy accept`, `/davy board`, `/davy result` (result is staff-only)
- `/country affiliate`, `/country score`, `/country close-week` (scoring/closure are staff-only)

Morgans:

- `/lore`
- `/news latest`, `/news publish` (publishing is staff-only)
- `/bounty board`

Imu (staff only):

- `/government bounty`
- `/government emergency`

## How to play (the short version)

1. **Claim a flag** — `/crew claim` a canon crew or `/crew create` your own. You get a role and a private deck channel instantly.
2. **Pick your character** — canon crews offer their anime-safe members as playable slots.
3. **Fight Davy Back style** — `/davy challenge` with one of three stakes:
   - *Berries*: 50 BP escrowed per side, winner takes the pot.
   - *Crew member*: winner may `/crew poach` one sailor from the loser within 48 hours. Yes, really.
   - *Bragging rights*: pride only.
4. **Rule the seas** — wins, losses and war chests show on `/crew leaderboard`; every result is drafted as a Morgans story.

Undermanned or inactive crews become *vulnerable* — anyone can challenge them without acceptance (once per fortnight). Losers get 3 days of recovery protection. That's the whole rulebook.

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
- Berry stakes are escrowed transactionally; losers get 3 days of protection and vulnerable crews defend at most once per fortnight.
- Poaching is limited to one sailor per crew_member fight, within 48 hours, never a captain.
- Recruitment rights never transfer a Discord member automatically — poaching moves the row, the sailor keeps their voice.
- Government emergencies are limited to 24–168 hours and record fair terms.
- Public APIs return only aggregate opted-in representative counts—not user IDs.

Existing SQLite databases auto-migrate on startup (new columns added; stale weekly-influence scratch tables are reset).

The schema also includes membership history, rounds/stakes, alliance history, contributions, territory history, consent, articles and government actions so the MVP can grow without replacing its data model.
