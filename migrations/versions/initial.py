from alembic import op

revision = "001"
down_revision = None


def upgrade():
    for table, columns in {
        "customers": "name text unique not null,active boolean not null default true,key_hash text unique not null",
        "integrations": "customer uuid not null references customers,name text not null,unique(customer,name)",
        "profiles": "integration uuid not null references integrations,version int not null,config jsonb not null,unique(integration,version)",
        "mappings": "integration uuid not null references integrations,version int not null,rules jsonb not null,unique(integration,version)",
        "records": "integration uuid not null references integrations,kind text not null,external text not null,data jsonb not null,unique(integration,kind,external)",
        "events": "integration uuid not null references integrations,external text not null,correlation uuid not null,payload jsonb not null,status text not null default 'queued',error text,version int not null,foreign key(integration,version) references mappings(integration,version),unique(integration,external)",
        "attempts": "event uuid not null references events,status text not null,error text,version int not null",
        "runs": "integration uuid not null references integrations,correlation uuid not null,version int not null,succeeded int not null,failed int not null,error text",
        "audit": "customer uuid not null references customers,action text not null,correlation uuid not null,subject uuid not null",
    }.items():
        op.execute(
            f"create table {table}(id uuid primary key default gen_random_uuid(),created timestamptz not null default now(),{columns})"
        )
    op.execute("create index work on events(status,created)")
    op.execute("create index history on runs(integration,created)")
    op.execute("create index replay on attempts(event)")


def downgrade():
    for t in [
        "audit",
        "runs",
        "attempts",
        "events",
        "records",
        "mappings",
        "profiles",
        "integrations",
        "customers",
    ]:
        op.drop_table(t)
