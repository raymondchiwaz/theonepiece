from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import settings
from .models import Base

engine = create_async_engine(settings().database_url)
Session = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with Session() as session:
        yield session


NEW_COLUMNS = {
    "server_crews": {"wins": "INTEGER DEFAULT 0 NOT NULL", "losses": "INTEGER DEFAULT 0 NOT NULL"},
    "bounties": {
        "member_name": "VARCHAR(150) DEFAULT '' NOT NULL",
        "avatar_url": "TEXT",
    },
    "davy_fights": {"poached": "BOOLEAN DEFAULT 0 NOT NULL"},
}
DROP_TABLES = ("crew_ratings", "fight_rounds", "country_influence", "territory_history", "country_affiliations")


async def _migrate_sqlite(conn) -> None:
    for table, columns in NEW_COLUMNS.items():
        rows = (await conn.execute(text(f"PRAGMA table_info({table})"))).fetchall()
        existing = {row[1] for row in rows}
        if not existing:
            continue
        for name, ddl in columns.items():
            if name not in existing:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
    for table in DROP_TABLES:
        await conn.execute(text(f"DROP TABLE IF EXISTS {table}"))


async def init_db() -> None:
    async with engine.begin() as conn:
        if engine.url.get_backend_name() == "sqlite":
            await _migrate_sqlite(conn)
        await conn.run_sync(Base.metadata.create_all)
