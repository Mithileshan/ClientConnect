import hmac
import os
import time
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, Field


class Profile(BaseModel):
    endpoint: str = Field(pattern=r"^/[a-zA-Z0-9_/-]+$")
    client: str = Field(pattern="^[A-Z]{1,24}$")
    auth: Literal["oauth", "header", "basic"] = "oauth"
    headers: dict[Literal["X-Region", "Accept-Language"], str] = {}
    timeout: float = Field(3, gt=0, le=15)
    retries: int = Field(3, ge=0, le=5)


def secret(client):
    return (
        os.environ.get("UPSTREAM_" + client)
        or hmac.digest(
            os.environ["MOCK_ROOT"].encode(), client.encode(), "sha256"
        ).hex()
    )


class Adapter(Protocol):
    def pages(self, p: Profile): ...


class Upstream(Exception):
    pass


class Rest:
    def __init__(self, client):
        self.client = client
        self.tokens = {}

    def token(self, p):
        cached = self.tokens.get(p.client)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        r = self.client.post(
            "/oauth/token",
            auth=(p.client, secret(p.client)),
            data={"grant_type": "client_credentials"},
            timeout=p.timeout,
        )
        if r.status_code != 200:
            raise httpx.HTTPStatusError("oauth", request=r.request, response=r)
        body = r.json()
        self.tokens[p.client] = (
            body["access_token"],
            time.monotonic() + int(body["expires_in"]) - 1,
        )
        return body["access_token"]

    def page(self, p, page):
        for attempt in range(p.retries + 1):
            delay = 0.1 * 2**attempt
            try:
                headers = p.headers.copy()
                auth = None
                if p.auth == "oauth":
                    headers["Authorization"] = "Bearer " + self.token(p)
                elif p.auth == "basic":
                    auth = (p.client, secret(p.client))
                else:
                    headers["X-Key"] = secret(p.client)
                r = self.client.get(
                    p.endpoint,
                    params={"page": page},
                    headers=headers,
                    auth=auth,
                    timeout=p.timeout,
                )
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if code == 401:
                    self.tokens.pop(p.client, None)
                elif code == 429:
                    wait = e.response.headers.get("retry-after", "")
                    if wait.isdigit():
                        if int(wait) > 10:
                            raise Upstream("rate limited")
                        delay = max(delay, int(wait))
                elif code < 500:
                    raise Upstream("request rejected")
                error = "http " + str(code)
            except httpx.RequestError:
                error = "transport"
            if attempt < p.retries:
                time.sleep(delay)
        raise Upstream(error)

    def pages(self, p):
        for n in range(1, 101):
            body = self.page(p, n)
            if not isinstance(body, dict) or not isinstance(body.get("items"), list):
                raise Upstream("schema")
            yield from body["items"]
            if not body.get("next"):
                return
        raise Upstream("page limit")
