"""Scenario sandbox. Reprice all mandates before signing. Never take a client-supplied amount."""

import json, threading, time
from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict
from ledger import BASE, Journal, require, digest

DIR = BASE / "static" / "scenes"
ITEMS = json.loads((DIR / "catalog.js").read_text(encoding="utf8").split("=", 1)[1])


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    s: int = Field(ge=0, le=3)
    target: int = Field(ge=-1, lt=len(ITEMS))
    floor: int = Field(ge=60, le=120)
    budget: int = Field(ge=1, le=10000)
    date: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    tags: list[str] = Field(max_length=3)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern="^HQ-[0-9A-F]{8}$")
    action: Literal["open", "accept", "issue", "fix", "refund"]
    params: Params | None = None


def offer(p):
    if p.s == 0:
        require(
            p.target in (0, 4, 8)
            and date(2026, 1, 1) <= date.fromisoformat(p.date) <= date(2099, 12, 28),
            "请检查目的地和日期",
        )
    if p.s == 2:
        require(p.target in (18, 19, 20) and p.floor % 3 == 0, "请检查议价参数")
    choices = [
        x
        for x in ITEMS
        if x["s"] == p.s
        and (
            p.target == -1
            or x["id"] == p.target
            or (p.s == 0 and x["city"] == ITEMS[p.target]["city"])
        )
        and set(p.tags) <= set(x["tags"])
    ]
    require(choices, "没有匹配项目")
    x = min(choices, key=lambda a: a["price"])
    if p.s != 2:
        require(x["price"] <= p.budget, "报价超出授权")
        return x, x["price"]
    limit = p.budget // 3 * 3
    ask, bid = 120, min(60, limit)
    for _ in range(5):
        if bid >= p.floor:
            return x, bid
        ask = max(p.floor, ask - 9)
        bid = min(limit, bid + 12, ask)
    raise ValueError("双方未达成一致")


def verify(item, broken):
    # Simulate a merchant response. Only the contracted fields are verifiable here.
    if item["s"] == 2:
        expected = [line[1] for line in item["lines"]]
        bad = ""
    else:
        expected = [row["after"] for row in item["rows"]]
        bad = item["rows"][2]["before"]
    delivered = expected[:]
    if broken:
        delivered[2] = bad
    return [dict(expected=a, actual=b, ok=a == b) for a, b in zip(expected, delivered)]


class Gallery:
    def __init__(self, home, mode):
        self.path = home / "scenes.db"
        self.mode = mode
        self.lock = threading.RLock()
        self.j = None

    def close(self):
        if self.j:
            self.j.db.close()

    def handle(self, c=None):
        with self.lock:
            if self.j is None:
                self.j = Journal(self.path, self.mode)
            j = self.j
            if c:
                token = c.id + "-" + c.action
                fp = digest(c.model_dump())
                if token in j.seen:
                    require(j.seen[token]["input"] == fp, "重复请求的参数不同")
                else:
                    order, k, title = self.transition(c)
                    j.push(order, k, title, token, fp)
            events = {oid: [] for oid in j.orders}
            for e in j.events:
                events[e["order"]["id"]].append(
                    dict(
                        title=e["title"],
                        proof=e["args"][3],
                        signature=e["signature"],
                        address=j.address,
                        **e["receipt"],
                    )
                )
            return dict(
                mode={"evm": "本地 EVM", "besu": "Besu 实验链", "sql": "SQL 对照"}[
                    self.mode
                ],
                orders=[
                    dict(x, events=events[x["id"]]) for x in reversed(j.orders.values())
                ],
            )

    def transition(self, c):
        act = c.action
        if act == "open":
            require(c.params and c.id not in self.j.orders, "请检查委托")
            x, v = offer(c.params)
            require(v <= self.j.totals()["available"], "积分不足")
            return (
                dict(
                    id=c.id,
                    params=c.params.model_dump(),
                    s=x["s"],
                    item=x["id"],
                    catalogHash=digest(x),
                    price=v,
                    rule=1,
                    feeCap=0,
                    fee=0,
                    paid=0,
                    held=v,
                    refund=0,
                    status="待交付",
                    at=int(time.time() * 1000),
                ),
                0,
                f"授权并托管 {v} 分",
            )
        require(c.id in self.j.orders and c.params is None, "订单请求无效")
        o = self.j.orders[c.id].copy()
        x = ITEMS[o["item"]]
        require(digest(x) == o["catalogHash"], "商品版本发生变化")
        v = o["price"]
        if o["status"] == "待交付" and act in ("issue", "accept"):
            if o["s"] < 2:
                if act == "issue":
                    return (
                        dict(o, held=0, refund=v, status="全额退款"),
                        7,
                        "未履约，全额退款",
                    )
            else:
                o["checks"] = verify(x, act == "issue")
                if not all(a["ok"] for a in o["checks"]):
                    return (
                        dict(o, held=v // 3, paid=2 * v // 3, status="争议中"),
                        2,
                        "两项结清，冻结第三项",
                    )
            return dict(o, held=0, paid=v, status="已结清"), 1, "验收付款"
        require(
            o["status"] == "争议中" and act in ("fix", "refund"), "当前状态不允许此操作"
        )
        if act == "refund":
            return (
                dict(o, held=0, refund=v // 3, status="部分退款"),
                6,
                "补正超时，部分退款",
            )
        checks = verify(x, False)
        require(all(a["ok"] for a in checks), "仍未补齐")
        return (
            dict(o, checks=checks, held=0, paid=v, status="已结清"),
            5,
            "已补正并结清",
        )
