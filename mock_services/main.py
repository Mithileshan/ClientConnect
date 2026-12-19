import base64
import hmac
import secrets
import time

from fastapi import FastAPI, HTTPException, Request, Response

from app.adapter import secret

app = FastAPI()
tokens = {}
calls = {}


def basic(name):
    return "Basic " + base64.b64encode((name + ":" + secret(name)).encode()).decode()


@app.post("/oauth/token")
async def token(request: Request):
    if (
        request.headers.get("authorization") != basic("A")
        or await request.body() != b"grant_type=client_credentials"
    ):
        raise HTTPException(401)
    key = secrets.token_hex(24)
    tokens[key] = time.time() + 5
    return dict(access_token=key, expires_in=5, token_type="Bearer")


@app.get("/sample/{name}")
def sample(name: str, page: int = 1):
    return {
        **{
            "A": {"customer_id": page, "name": "Northwind", "state": "ACTIVE"},
            "B": {
                "clientId": "B" + str(page),
                "subject": "Login issue",
                "number": page,
            },
            "C": {"account": {"reference": "C" + str(page), "label": "Acorn"}},
        }[name],
        "updated": "2026-03-01T10:00:00+02:00",
    }


@app.get("/data/{name}")
def data(name: str, request: Request, page: int = 1):
    auth = request.headers.get("authorization", "")
    if not {
        "A": tokens.get(auth.removeprefix("Bearer "), 0) > time.time(),
        "B": hmac.compare_digest(request.headers.get("x-key", ""), secret("B")),
        "C": auth == basic("C"),
    }.get(name):
        raise HTTPException(401)
    calls[name] = calls.get(name, 0) + 1
    if calls[name] == 1 and name != "C":
        return Response(
            status_code=429 if name == "A" else 503, headers={"Retry-After": "0"}
        )
    return dict(items=[sample(name, page)], next=page < 2)


@app.get("/broken")
def broken():
    return Response(status_code=503)


@app.get("/invalid")
def invalid():
    return dict(items=[{}], next=False)
