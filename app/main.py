import hashlib
import hmac
import json
import os
import secrets
import time
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.exc import DataError, IntegrityError

from .adapter import Profile, Rest, Upstream
from .db import engine, first, latest, rows
from .mapping import Rules, transform
from .processing import apply

app = FastAPI(title="ClientConnect", version="1.0")
gateway = Rest(httpx.Client(base_url=os.environ["UPSTREAM_URL"], trust_env=False))
v = "/api/v1"
ix = v + "/integrations/{i}"
cx = v + "/customers"
ex = v + "/events/{event}"
bearer = HTTPBearer()
admin = os.environ["ADMIN_KEY"]
assert len(admin) >= 32


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def hook_key(i):
    return hmac.digest(
        os.environ["WEBHOOK_ROOT"].encode(), str(i).encode(), "sha256"
    ).hex()


def deny(code=403):
    raise HTTPException(
        code, "Operation denied" if code == 403 else "Invalid request or state"
    )


@app.middleware("http")
async def trace(request: Request, call_next):
    request.state.cid = uuid4()
    r = await call_next(request)
    r.headers["X-Correlation-ID"] = str(request.state.cid)
    print(
        json.dumps(
            dict(
                correlation=str(request.state.cid),
                status=r.status_code,
                method=request.method,
            )
        ),
        flush=True,
    )
    return r


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid input"}, 422)


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": "Conflicting record"}, 409)


def db():
    with engine.begin() as c:
        yield c


D = Depends(db, scope="function")


def scope(request: Request, key=Depends(bearer), c=D):
    if secrets.compare_digest(key.credentials.encode(), admin.encode()):
        return None
    a = first(
        c,
        "select id from customers where active and key_hash=:k",
        k=digest(key.credentials),
    )
    if not a:
        deny()
    return a["id"]


S = Depends(scope)


def check(owner, tenant):
    if tenant and owner != tenant:
        deny()


def integration(i: UUID, c=D, t=S):
    r = first(
        c,
        "select i.*,a.active from integrations i join customers a on a.id=i.customer where i.id=:i",
        i=i,
    )
    if not r:
        deny(404)
    check(r["customer"], t)
    if not r["active"]:
        deny()
    return r


Scoped = Depends(integration)


def audit(c, req, owner, subject, action):
    rows(
        c,
        "insert into audit(customer,subject,action,correlation) values(:o,:s,:a,:cid) returning id",
        o=owner,
        s=subject,
        a=action,
        cid=req.state.cid,
    )


def page(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    return dict(n=limit, o=offset)


P = Depends(page)


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class Change(BaseModel):
    active: bool


class Setup(Name):
    profile: Profile
    mapping: Rules


class Preview(BaseModel):
    payload: dict
    mapping: Rules | None = None


@app.get("/")
def dashboard():
    return FileResponse("dashboard/index.html")


@app.get("/health")
def health():
    return {"status": "up"}


@app.get("/ready")
def ready(c=D):
    rows(c, "select id from integrations limit 1")
    return health()


@app.get("/metrics")
def metrics(c=D, t=S):
    check(None, t)
    return PlainTextResponse(
        "".join(
            'clientconnect_events{status="' + r["status"] + '"} ' + str(r["n"]) + "\n"
            for r in rows(c, "select status,count(*) n from events group by status")
        )
    )


@app.post(cx, status_code=201)
def create(body: Name, req: Request, c=D, t=S):
    check(None, t)
    key = secrets.token_urlsafe(36)
    a = first(
        c,
        "insert into customers(name,key_hash) values(:name,:k) returning id,name,active",
        name=body.name,
        k=digest(key),
    )
    audit(c, req, a["id"], a["id"], "register")
    return dict(a, token=key)


@app.get(cx)
def customers(c=D, t=S, p=P):
    return rows(
        c,
        "select id,name,active from customers where id=coalesce(cast(:t as uuid),id) order by created limit :n offset :o",
        t=t,
        **p,
    )


@app.get(cx + "/{customer}")
def customer(customer: UUID, c=D, t=S):
    check(customer, t)
    return first(
        c, "select id,name,active from customers where id=:a", a=customer
    ) or deny(404)


@app.patch(cx + "/{customer}")
def change(customer: UUID, body: Change, req: Request, c=D, t=S):
    check(None, t)
    r = first(
        c,
        "update customers set active=:b where id=:a returning id,name,active",
        a=customer,
        b=body.active,
    ) or deny(404)
    audit(c, req, customer, customer, "active=" + str(body.active))
    return r


@app.get(cx + "/{customer}/audit")
def logs(customer: UUID, c=D, t=S, p=P):
    check(customer, t)
    return rows(
        c,
        "select * from audit where customer=:a order by created desc limit :n offset :o",
        a=customer,
        **p,
    )


@app.get(cx + "/{customer}/integrations")
def integrations(customer: UUID, c=D, t=S, p=P):
    check(customer, t)
    return rows(
        c,
        """select i.*,a.active,(select count(*) from events where integration=i.id and status='failed') failures,
 (select error from runs where integration=i.id order by created desc limit 1) last_error
 from integrations i join customers a on a.id=i.customer where customer=:a order by created limit :n offset :o""",
        a=customer,
        **p,
    )


def version(c, table, i, field, data):
    first(c, "select id from integrations where id=:i for update", i=i)
    n = (latest(c, table, i) or {"version": 0})["version"] + 1
    return first(
        c,
        f"insert into {table}(integration,version,{field}) values(:i,:n,cast(:data as jsonb)) returning *",
        i=i,
        n=n,
        data=data.model_dump_json(exclude_defaults=True),
    )


@app.post(cx + "/{customer}/integrations", status_code=201)
def setup(customer: UUID, body: Setup, req: Request, c=D, t=S):
    check(None, t)
    customer_row = first(c, "select active from customers where id=:a", a=customer)
    if not customer_row or not customer_row["active"]:
        deny()
    i = first(
        c,
        "insert into integrations(customer,name) values(:a,:n) returning id",
        a=customer,
        n=body.name,
    )["id"]
    version(c, "profiles", i, "config", body.profile)
    version(c, "mappings", i, "rules", body.mapping)
    audit(c, req, customer, i, "configure")
    return dict(id=i, webhook_key=hook_key(i))


@app.post(ix + "/profiles", status_code=201)
def profile(body: Profile, req: Request, r=Scoped, c=D, t=S):
    check(None, t)
    audit(c, req, r["customer"], r["id"], "profile")
    return version(c, "profiles", r["id"], "config", body)


@app.post(ix + "/mappings", status_code=201)
def mapping(body: Rules, req: Request, r=Scoped, c=D):
    audit(c, req, r["customer"], r["id"], "mapping")
    return version(c, "mappings", r["id"], "rules", body)


@app.post(ix + "/dry-run")
def preview(body: Preview, r=Scoped, c=D):
    m = latest(c, "mappings", r["id"])
    return dict(
        transform(body.payload, body.mapping or Rules.model_validate(m["rules"])),
        version=m["version"],
        draft=bool(body.mapping),
    )


@app.post(ix + "/check-auth")
def check_auth(r=Scoped, c=D, t=S):
    """Exercise configured credentials without importing records or returning data."""
    check(None, t)
    profile = Profile.model_validate(latest(c, "profiles", r["id"])["config"])
    try:
        # Fresh adapter bypasses cached tokens. Only trusted stored endpoints are eligible.
        Rest(gateway.client).page(profile, 1)
    except (Upstream, ValueError, KeyError, TypeError):
        return JSONResponse({"detail": "Upstream check failed"}, 502)
    return {"authenticated": True, "method": profile.auth}


def sync_context(i: UUID, key=Depends(bearer)):
    """Authenticate and pin mapping/profile versions in a short transaction only."""
    with engine.begin() as c:
        if secrets.compare_digest(key.credentials.encode(), admin.encode()):
            tenant = None
        else:
            account = first(
                c,
                "select id from customers where active and key_hash=:k",
                k=digest(key.credentials),
            )
            if not account:
                deny()
            tenant = account["id"]
        owner = integration(i, c, tenant)
        mapping = latest(c, "mappings", i)
        profile = Profile.model_validate(latest(c, "profiles", i)["config"])
        return {
            "id": owner["id"],
            "customer": owner["customer"],
            "mapping": mapping,
            "profile": profile,
        }


@app.post(ix + "/sync")
def sync(req: Request, ctx=Depends(sync_context)):
    i = ctx["id"]
    m = ctx["mapping"]
    profile = ctx["profile"]
    good = bad = 0
    error = None
    try:
        # Upstream HTTP pagination runs outside any database transaction.
        for data in gateway.pages(profile):
            try:
                # Each row commits in its own short transaction/savepoint so one
                # malformed record cannot abort the page or hold locks over HTTP.
                with engine.begin() as c:
                    problem = apply(c, i, data, m["rules"])
            except (DataError, IntegrityError):
                bad += 1
                error = "invalid record"
                continue
            except (ValueError, KeyError, TypeError):
                bad += 1
                error = "invalid upstream"
                continue
            if problem:
                bad += 1
                error = problem
            else:
                good += 1
    except Upstream as e:
        error = str(e)
        bad += 1
    with engine.begin() as c:
        audit(c, req, ctx["customer"], i, "sync")
        return first(
            c,
            "insert into runs(integration,version,correlation,succeeded,failed,error) values(:i,:v,:cid,:g,:b,:e) returning *",
            i=i,
            v=m["version"],
            cid=req.state.cid,
            g=good,
            b=bad,
            e=error,
        )


@app.post(v + "/webhooks/{i}", status_code=202)
async def receive(
    i: UUID,
    req: Request,
    x_timestamp: int = Header(),
    x_signature: str = Header(),
    x_event: str = Header(min_length=1, max_length=120),
    c=D,
):
    raw = await req.body()
    if len(raw) > 1048576:
        deny(413)
    signature = hmac.digest(
        hook_key(i).encode(), f"{x_timestamp}.{x_event}.".encode() + raw, "sha256"
    ).hex()
    if abs(time.time() - x_timestamp) > 300 or not hmac.compare_digest(
        signature.encode(), x_signature.encode()
    ):
        deny(401)
    try:
        payload = json.loads(raw)
    except ValueError:
        deny(400)
    if not isinstance(payload, dict):
        deny(400)
    r = integration(i, c, None)
    m = latest(c, "mappings", i)
    event = first(
        c,
        """insert into events(integration,external,correlation,payload,version) values(:i,:x,:cid,cast(:p as jsonb),:v)
 on conflict(integration,external) do nothing returning id,status""",
        i=i,
        x=x_event,
        cid=req.state.cid,
        p=raw.decode(),
        v=m["version"],
    )
    if event:
        audit(c, req, r["customer"], event["id"], "accepted")
    return event or first(
        c,
        "select id,status from events where integration=:i and external=:x",
        i=i,
        x=x_event,
    )


@app.get(ex)
def inspect(event: UUID, c=D, t=S):
    e = first(
        c,
        "select id,integration,external,correlation,created,version,status,error,tries,due from events where id=:e",
        e=event,
    ) or deny(404)
    integration(e["integration"], c, t)
    return dict(
        e,
        attempts=rows(
            c, "select * from attempts where event=:e order by created", e=event
        ),
    )


@app.post(ex + "/retry", status_code=202)
def retry(event: UUID, req: Request, c=D, t=S):
    e = inspect(event, c, t)
    i = e["integration"]
    r = integration(i, c, t)
    audit(c, req, r["customer"], event, "retry")
    return first(
        c,
        "update events set status='queued',error=null,tries=0,due=clock_timestamp(),version=:v where id=:e and status='failed' returning id,status",
        e=event,
        v=latest(c, "mappings", i)["version"],
    ) or deny(409)


def listing(table):
    def get(r=Scoped, c=D, p=P):
        fields = (
            "id,external,created,status,error,version,correlation"
            if table == "events"
            else "*"
        )
        return rows(
            c,
            f"select {fields} from {table} where integration=:i order by created desc limit :n offset :o",
            i=r["id"],
            **p,
        )

    app.get(ix + "/" + table, name=table)(get)


for table in ["runs", "events", "records", "mappings", "profiles"]:
    listing(table)
