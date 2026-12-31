"""Independent HTTP client. Running this creates one laboratory order."""

import json
from urllib.request import Request, urlopen
from uuid import uuid4


def api(path, body=None):
    req = Request(
        "http://127.0.0.1:8765/" + path,
        json.dumps(body).encode() if body else None,
        {"X-Pact": "1", "Content-Type": "application/json"},
    )
    with urlopen(req, timeout=60) as response:
        return json.load(response)


def call(op, **kw):
    r = api("api/command", {"op": op, "token": uuid4().hex, **kw})
    print(r["title"], r["receipt"]["tx"])
    return r["order"]["id"]


if __name__ == "__main__":
    print(api(".well-known/agent-card.json")["rules"])
    m = dict(budget=100, version="latest", case="P101")
    if api("api/quote", m)["selected"] < 0:
        raise SystemExit("无可用报价")
    oid = call("open", mandate=m)
    call("deliver", order=oid)
    call("handoff", order=oid, authorized=True, client="Agent B", supported=[1])
    call("verify", order=oid, method="free")
    call("advance", order=oid, hours=8)
    print(api("api/verify"))
