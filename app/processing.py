import json

from sqlalchemy.exc import DataError, IntegrityError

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
 where e.status='queued' and a.active and e.due<=clock_timestamp() order by e.due,e.created limit 1 for update of e skip locked""",
    )
    if not e:
        return False
    count = e["tries"] + 1
    try:
        # A failed SQL statement must not abort the transaction that journals the failure.
        with c.begin_nested():
            error = apply(c, e["integration"], e["payload"], e["rules"])
        status = "failed" if error else "processed"
    except (DataError, IntegrityError):
        error, status = "invalid record", "failed"
    except Exception:
        # Unknown exceptions get a bounded retry budget. Never store raw customer data.
        status = "queued" if count < 4 else "failed"
        error = "processing exception"
    params = dict(id=e["id"], s=status, err=error, v=e["version"])
    delay = 2 ** (count - 1) if status == "queued" else 0
    rows(
        c,
        """update events set status=:s,error=:err,tries=tries+1,
        due=clock_timestamp()+:delay * interval '1 second' where id=:id returning id""",
        delay=delay,
        **params,
    )
    rows(
        c,
        "insert into attempts(event,status,error,version) values(:id,:s,:err,:v) returning id",
        **params,
    )
    return True
