"""Core persistence operations shared by authentication protocols.

Callers pass an existing connection so protocol changes and replay revocations
share the same explicit SQLite writer transaction.
"""

from sqlalchemy import delete, insert, select, update

from nextbench.models.portfolio import portfolios, users


async def one(connection, table, **filters):
    result = await connection.execute(select(table).filter_by(**filters))
    return result.mappings().first()


async def rows(connection, table, **filters):
    # Postgres has no implicit insertion order; keep listings stable.
    order = [table.c.created_at] if "created_at" in table.c else []
    query = select(table).filter_by(**filters).order_by(*order, table.c.id)
    result = await connection.execute(query)
    return result.mappings().all()


async def add(connection, table, **values):
    await connection.execute(insert(table).values(**values))


async def change(connection, table, identifier, **values):
    await connection.execute(
        update(table).where(table.c.id == identifier).values(**values)
    )


async def remove(connection, table, identifier):
    await connection.execute(delete(table).where(table.c.id == identifier))


async def purge_expired(connection, table, current):
    """Only for short-lived protocol state, never spent grant/token history."""
    await connection.execute(delete(table).where(table.c.expires_at <= current))


async def live_owner(connection, user_id, portfolio_id=None):
    user = await one(connection, users, id=user_id)
    portfolio = await one(connection, portfolios, owner_user_id=user_id)
    if not user or user["disabled_at"] is not None or not portfolio:
        return None
    if portfolio_id is not None and portfolio["id"] != portfolio_id:
        return None
    return user, portfolio
