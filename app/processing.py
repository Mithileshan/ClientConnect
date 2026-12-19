import json

from .db import first, rows
from .mapping import Rules, transform


def apply(c, i, payload, rules):
    result = transform(payload, Rules.model_validate(rules))
    if not result["valid"]:
        return ", ".join(sorted(set(result["errors"]) | set(result["missing"])))
    data = result["transformed"]
    rows(
        c,
        """insert into records(integration,kind,external,data) values(:i,:k,:x,cast(:d as jsonb))
 on conflict(integration,kind,external) do update set data=excluded.data
 where cast(records.data->>'updated' as timestamptz)<=cast(excluded.data->>'updated' as timestamptz) returning id""",
        i=i,
        k=data["kind"],
        x=data.get("ticket_id") if data["kind"] == "ticket" else data["customer_id"],
        d=json.dumps(data),
    )


def process(c):
    e = first(
        c,
        """select e.*,m.rules from events e join mappings m using(integration,version)
 join integrations i on i.id=e.integration join customers a on a.id=i.customer
 where e.status='queued' and a.active order by e.created limit 1 for update of e skip locked""",
    )
    if not e:
        return False
    error = apply(c, e["integration"], e["payload"], e["rules"])
    params = dict(
        id=e["id"], s="failed" if error else "processed", err=error, v=e["version"]
    )
    rows(
        c, "update events set status=:s,error=:err where id=:id returning id", **params
    )
    rows(
        c,
        "insert into attempts(event,status,error,version) values(:id,:s,:err,:v) returning id",
        **params,
    )
    return True
