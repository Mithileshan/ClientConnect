import hmac
import json
import time
import uuid
from pathlib import Path

import httpx

from .common import command, measure, report, screenshots, wait

url = "http://127.0.0.1:18100"
key = dict(x.split("=", 1) for x in Path(".env").read_text().splitlines())["ADMIN_KEY"]
api = httpx.Client(
    base_url=url + "/api/v1/", headers={"Authorization": "Bearer " + key}, timeout=30
)


def post(path, body):
    return api.post(path, json=body).raise_for_status().json()


def get(path):
    return api.get(path).raise_for_status().json()


def main():
    feeds = []
    for name in "ABC":
        customer = post("customers", {"name": name + " · " + uuid.uuid4().hex[:6]})
        config = json.loads(Path("configs/" + name + ".json").read_text())
        entry = post("customers/" + customer["id"] + "/integrations", config)
        path = "integrations/" + entry["id"]
        assert post(path + "/check-auth", {}) == {
            "authenticated": True,
            "method": config["profile"]["auth"],
        }
        assert get(path + "/records") == []
        assert post(path + "/sync", {})["succeeded"] == 2
        assert (
            len(get(path + "/records")) == 2
            and len(get(path + "/records?limit=1")) == 1
        )
        feeds.append((customer, config, entry, path))
    customer, config, entry, path = feeds[0]
    assert (
        api.get(
            path + "/runs", headers={"Authorization": "Bearer " + feeds[1][0]["token"]}
        ).status_code
        == 403
    )
    assert (
        not post(path + "/dry-run", {"payload": {}})["valid"]
        and len(get(path + "/records")) == 2
    )
    assert api.patch("customers/" + customer["id"], json={"active": False}).is_success
    assert api.get(path + "/runs").status_code == 403
    assert api.patch("customers/" + customer["id"], json={"active": True}).is_success

    def deliver(x, age=0, key=entry["webhook_key"]):
        t = str(int(time.time()) - age)
        body = json.dumps(
            dict(
                customer_id=x,
                name="Atlas",
                state="ACTIVE",
                updated="2026-02-01T10:00:00Z",
            )
        ).encode()
        sig = hmac.digest(
            key.encode(), (t + "." + x + ".").encode() + body, "sha256"
        ).hex()
        return api.post(
            "webhooks/" + entry["id"],
            content=body,
            headers={"X-Event": x, "X-Timestamp": t, "X-Signature": sig},
        )

    assert (
        deliver("bad", key="invalid").status_code == 401
        and deliver("old", 301).status_code == 401
    )
    broken = json.loads(json.dumps(config["mapping"]))
    broken["fields"]["title"]["source"] = "absent"
    post(path + "/mappings", broken)
    command("docker", "compose", "stop", "worker")
    e = deliver("recovery").raise_for_status().json()
    assert e["status"] == "queued" and deliver("recovery").json()["id"] == e["id"]
    command("docker", "compose", "start", "worker")
    event = "events/" + e["id"]
    wait(lambda: get(event)["status"] == "failed")
    post(path + "/mappings", config["mapping"])
    post(event + "/retry", {})
    wait(lambda: get(event)["status"] == "processed")
    assert deliver("recovery").json()["id"] == e["id"]
    assert api.post(event + "/retry").status_code == 409
    assert len(get(event)["attempts"]) == 2 and len(get(path + "/records")) == 3

    def browser(p, shot):
        p.fill("#token", customer["token"])
        p.click("#load")
        p.wait_for_selector("#events button")
        shot("configuration")
        p.click("#preview")
        p.wait_for_function(
            "document.querySelector('#result').textContent.includes('transformed')"
        )
        shot("preview")
        p.click("#events button")
        p.wait_for_function(
            "document.querySelector('#detail').textContent.includes('processed')"
        )
        shot("recovery")

    screenshots(url, browser, "/docs")

    def send(_):
        event = "events/" + deliver(uuid.uuid4().hex).raise_for_status().json()["id"]
        wait(lambda: get(event)["status"] == "processed")
        return "ok"

    send(0)
    data = [
        measure("webhook to processed", 30, n, send) for n in (1, 6) for _ in range(2)
    ]
    assert len(get(path + "/records?limit=200")) == 124
    assert len(get(path + "/events?limit=200")) == 122
    report(
        data,
        warmup=1,
        runtime=command(
            "docker", "compose", "exec", "-T", "api", "python", "--version"
        ),
    )


if __name__ == "__main__":
    main()
