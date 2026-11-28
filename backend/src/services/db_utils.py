from collections.abc import Sequence

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession


async def upsert_increment(
    session: AsyncSession, model, rows: Sequence[dict], key_cols: Sequence[str]
) -> None:
    """INSERT rows; on key conflict add the new `count` to the stored one (PostgreSQL + SQLite)."""
    if not rows:
        return
    dialect = session.get_bind().dialect.name
    insert = {"postgresql": postgresql.insert, "sqlite": sqlite.insert}[dialect]
    stmt = insert(model.__table__).values(list(rows))
    stmt = stmt.on_conflict_do_update(
        index_elements=list(key_cols),
        set_={"count": model.__table__.c.count + stmt.excluded.count},
    )
    await session.execute(stmt)
