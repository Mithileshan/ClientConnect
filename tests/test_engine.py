import json
from pathlib import Path

import httpx
import pytest

from app.adapter import Profile, Rest, Upstream
from app.mapping import Rules, transform


def test_nested():
    rules = Rules.model_validate(
        json.loads(Path("configs/C.json").read_text())["mapping"]
    )
    data = transform(
        dict(
            account=dict(reference=45, label="Desk"),
            updated="2025-01-01T01:00:00+01:00",
        ),
        rules,
    )
    assert (
        data["valid"]
        and data["transformed"]["customer_id"] == "45"
        and "00:00:00" in data["transformed"]["updated"]
    )
    assert "title" in transform({}, rules)["missing"]


def test_renew(monkeypatch):
    monkeypatch.setenv("UPSTREAM_A", "fixture")
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(200, json={"access_token": "test", "expires_in": 60})

    a = Rest(
        httpx.Client(transport=httpx.MockTransport(handler), base_url="http://mock")
    )
    p = Profile(client="A", endpoint="/data")
    a.token(p)
    a.token(p)
    assert len(calls) == 1
    a.tokens["A"] = ("old", 0)
    assert a.token(p) == "test" and len(calls) == 2


@pytest.mark.parametrize("status", [429, 503])
def test_exhaust(monkeypatch, status):
    monkeypatch.setenv("UPSTREAM_A", "fixture")
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(status)

    a = Rest(
        httpx.Client(transport=httpx.MockTransport(handler), base_url="http://mock")
    )
    with pytest.raises(Upstream):
        a.page(Profile(client="A", endpoint="/data", auth="header", retries=1), 1)
    assert len(calls) == 2
