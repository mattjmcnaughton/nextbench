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
    # One round trip: owner_user_id is unique, so the join yields at most one row.
    row = (
        (
            await connection.execute(
                select(
                    *(c.label(f"user_{c.name}") for c in users.c),
                    *(c.label(f"portfolio_{c.name}") for c in portfolios.c),
                )
                .select_from(
                    users.outerjoin(
                        portfolios, portfolios.c.owner_user_id == users.c.id
                    )
                )
                .where(users.c.id == user_id)
            )
        )
        .mappings()
        .first()
    )
    if not row or row["user_disabled_at"] is not None or row["portfolio_id"] is None:
        return None
    user = {c.name: row[f"user_{c.name}"] for c in users.c}
    portfolio = {c.name: row[f"portfolio_{c.name}"] for c in portfolios.c}
    if portfolio_id is not None and portfolio["id"] != portfolio_id:
        return None
    return user, portfolio
