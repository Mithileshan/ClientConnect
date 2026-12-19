from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute(
        "alter table events add column tries integer not null default 0, add column due timestamptz not null default now()"
    )
    op.execute("create index ready_events on events(due,created) where status='queued'")


def downgrade():
    op.execute("drop index ready_events")
    op.execute("alter table events drop column tries, drop column due")
