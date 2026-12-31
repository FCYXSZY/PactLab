"""Isolated quote & delivery actor. Structured JSON lines over private stdio."""

import json, sys
from pathlib import Path
from eth_account import Account
from eth_account.messages import encode_defunct

BASE = Path(__file__).resolve().parent
MARKET = json.loads(
    (BASE / "static/v2/market.js").read_text(encoding="utf8").split("=", 1)[1]
)
CASES = json.loads((BASE / "samples/cases.json").read_text(encoding="utf8"))
TEXTS = [
    [
        "The city wakes up. / 城市苏醒。",
        "A train passes by. / 列车驶过。",
        "We reach the river. / 我们抵达河边。",
    ],
    [
        "A leaf falls. / 树叶落下。",
        "Birds sing. / 鸟儿歌唱。",
        "The mist lifts. / 雾气散去。",
    ],
]


def goods(s, option):
    if s == 2:
        return TEXTS[option]
    if s == 3:
        return [x["after"] for x in CASES[option * 3 : option * 3 + 3]]
    return ["已确认"]


def answer(index, request):
    s, o = request["s"], request["option"]
    m = MARKET[s]
    item = m["goods"][index]
    floor = item[2] + m["extra"][o]
    delta = 3 * (2 + index) if s >= 2 else 3 * (6 + index * 2)
    if request["op"] == "deliver":
        items = list(goods(s, o))
        if request["broken"]:
            items[-1] = CASES[3 * o + 2]["before"] if s == 3 else ""
        return {"items": items}
    # Seller concedes at a different rate on each round. Buyer never sends its budget.
    ask = floor + (3 - request["round"]) * delta
    return {"ask": ask, "accept": request["bid"] >= ask}


def encoded(payload):
    return encode_defunct(
        text=json.dumps(
            payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")
        )
    )


if __name__ == "__main__":
    key = Account.create()
    idx = int(sys.argv[1])
    print(key.address, flush=True)
    for line in sys.stdin:
        msg = json.loads(line)
        reply = dict(request=msg, result=answer(idx, msg), provider=idx)
        sig = key.sign_message(encoded(reply)).signature.hex()
        print(json.dumps(dict(payload=reply, signature=sig)), flush=True)
