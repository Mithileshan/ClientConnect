"""Executed inside the API container. Test rows remain invisible to other workers."""

from sqlalchemy import text

from app import processing
from app.db import engine


def inject(conn, integration, payload, rules):
    if payload["type"] == "bad":
        conn.execute(text("select 1/0"))
    if payload["type"] == "transient" and not inject.failed:
        inject.failed = True
        raise TimeoutError()


inject.failed = False
processing.apply = inject
with engine.connect() as db:

    def sql(statement, **params):
        return db.execute(text(statement), params)

    customer = sql(
        "insert into customers(name,key_hash) values('test','synthetic') returning id"
    ).scalar_one()
    feed = sql(
        "insert into integrations(customer,name) values(:c,'test') returning id",
        c=customer,
    ).scalar_one()
    sql("insert into mappings(integration,version,rules) values(:i,1,'{}')", i=feed)
    for delay, name in enumerate(["bad", "valid", "transient"]):
        sql(
            """insert into events(integration,external,correlation,payload,version,due)
            values(:i,:n,gen_random_uuid(),jsonb_build_object('type',cast(:n as text)),1,
            clock_timestamp()-interval '1 hour'+:d * interval '1 second')""",
            i=feed,
            n=name,
            d=delay,
        )

    def state(name):
        return sql("select status,tries from events where external=:n", n=name).one()

    # PostgreSQL division by zero is permanent. Prove unrelated events still progress.
    assert processing.process(db) and state("bad") == ("failed", 1)
    assert processing.process(db) and state("valid") == ("processed", 1)
    assert processing.process(db) and state("transient") == ("queued", 1)
    assert not processing.process(db)
    sql("update events set due=clock_timestamp() where external='transient'")
    assert processing.process(db) and state("transient") == ("processed", 2)

    def poison(*args):
        raise RuntimeError("simulated failure")

    processing.apply = poison
    sql("update events set status='queued',tries=0 where external='bad'")
    for n in range(1, 5):
        sql("update events set due=clock_timestamp() where external='bad'")
        assert processing.process(db)
        assert state("bad") == ("queued" if n < 4 else "failed", n)
    assert not processing.process(db)
    assert sql("select count(*) from attempts").scalar_one() == 8
    db.rollback()
