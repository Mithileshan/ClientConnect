import os

from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)


def rows(c, q, **params):
    return list(c.execute(text(q), params).mappings())


def first(c, q, **params):
    return next(iter(rows(c, q, **params)), None)


def latest(c, table, i):
    return first(
        c,
        f"select * from {table} where integration=:i order by version desc limit 1",
        i=i,
    )
