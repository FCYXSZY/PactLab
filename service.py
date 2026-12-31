"""Application boundary. All deadlines use explicit per-order laboratory hours."""

import copy, threading, time, secrets
from agents import CASES, Input, Mandate, decide, delivery, group, reasons, scope
from pydantic import Field
from typing import Literal
from ledger import digest, require
from ledger import Journal, ROLE
from pydantic import model_validator
from eth_account.messages import encode_defunct
from web3 import Web3


class Command(Input):
    op: Literal[
        "open",
        "deliver",
        "fix",
        "advance",
        "challenge",
        "submit",
        "pay",
        "refund",
        "handoff",
        "verify",
        "revoke",
    ]
    token: str = Field(min_length=8, max_length=92, pattern=r"^[a-zA-Z0-9_-]+$")
    order: str = ""
    mandate: Mandate | None = None
    reason: str = Field(default="", max_length=400)
    role: Literal["买方", "卖方", "复核人", "核验方"] = "买方"
    hours: int = Field(default=8, ge=1, le=720)
    client: str = Field(default="Agent B", min_length=1, max_length=40)
    supported: list[int] = Field(default=[1, 2], max_length=2)
    authorized: bool = False
    count: int = Field(default=34, ge=1, le=100)
    method: Literal["free", "pool", "reuse"] = "free"
    chance: int = Field(default=90, ge=0, le=100)
    peers: list[str] = Field(default=[], max_length=20)
    report: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def valid(self):
        require(
            (self.op == "open" and self.mandate and not self.order)
            or (self.op != "open" and self.order and not self.mandate),
            "请指定订单或新委托",
        )
        return self


class Market:
    def __init__(self, path, mode="evm", dsn=None):
        self.j = Journal(path, mode, dsn)
        self.lock = threading.RLock()

    def overview(self):
        with self.lock:
            j = self.j
            return dict(
                mode=j.mode,
                storage="PostgreSQL" if j.pg else "SQLite",
                address=j.address,
                wallets=[w.address for w in j.keys],
                totals=j.totals(),
                orders=list(j.orders.values())[::-1],
                pending=j.failed,
                events=[
                    dict(
                        title=e["title"],
                        id=e["order"]["id"],
                        hash=e["hash"],
                        proof=e["args"][3],
                        at=e["order"]["at"],
                        role=ROLE[e["args"][2]],
                        **e["receipt"],
                    )
                    for e in j.events[::-1]
                ],
            )

    def member(self, s, chance=90):
        return dict(
            id=s["id"],
            scope=scope(s["source"]),
            cap=s["feeCap"],
            loss=s["held"],
            coverage=["latest", "history"],
            version=s["mandate"]["version"],
            balance=self.j.totals()["available"],
            remaining=s["limit"] - s["hour"],
            chance=chance,
        )

    def proposal(self, s, c):
        require(s["status"] == "争议中" and not s.get("report"), "仅未核验争议可参加")
        members = [self.member(s, c.chance)]
        for oid in c.peers:
            other = self.j.orders.get(oid)
            require(
                other and other["status"] == "争议中" and not other.get("report"),
                "参与订单无效",
            )
            members.append(self.member(other))
        actual = len(members)
        require(c.count >= actual, "总数不能少于本地订单数")
        for i in range(c.count - actual):
            members.append(
                dict(
                    members[0],
                    id="Z-peer-%03d" % i,
                    cap=20,
                    balance=1000,
                    remaining=24,
                    chance=90,
                )
            )
        out = group(members)
        out.update(local=actual, virtual=c.count - actual, own=out["costs"][s["id"]])
        out["localSum"] = sum(out["costs"][m["id"]] for m in members[:actual])
        if out["localSum"] > self.j.totals()["available"]:
            out["ok"] = False
            out["issues"].append("账户余额不足")
        return out

    def create(self, c, fp):
        m = c.mandate
        a = decide(m, self.j.totals()["available"])
        require(a["selected"] >= 0, "无符合条件的报价或代理放弃交易，未扣款")
        q = a["offers"][a["selected"]]
        require(not reasons(m, q, self.j.totals()["available"]), "授权不匹配")
        price = q["price"]
        oid = "TX-" + secrets.token_hex(4).upper()
        p = CASES[m.case]
        terms = dict(
            id=oid,
            mandate=m.model_dump(),
            source=p,
            price=price,
            supplier=q["vendor"],
            rule=m.rule,
            feeCap=m.cap,
            remedyHours=8 if m.rule == 1 else 12,
            reviewer=self.j.keys[2].address,
        )
        h = digest(terms)
        signed = [
            Web3.to_hex(w.sign_message(encode_defunct(hexstr=h)).signature)
            for w in self.j.keys[:2]
        ]
        s = dict(
            **terms,
            offers=a["offers"],
            held=price,
            paid=0,
            refund=0,
            fee=0,
            status="待交付",
            hour=0,
            client="Agent A",
            statements=[],
            agreement=h,
            signatures=signed,
            limit=m.due,
        )
        return self.save(s, 0, "买卖双方确认条款，托管 %d 积分" % price, c.token, fp)

    def save(self, s, k, title, token, fp):
        return self.commit([(s, k, title, token, fp)])

    def commit(self, steps):
        for s, *_ in steps:
            s["at"] = int(time.time() * 1000)
            require(
                min(s["held"], s["paid"], s["refund"]) >= 0
                and s["paid"] + s["refund"] + s["held"] == s["price"],
                "积分不守恒",
            )
        e = self.j.batch(steps)[-1]
        return dict(
            order=e["order"], receipt=e["receipt"], title=e["title"], repeated=False
        )

    def report(self, s, c, fp):
        require(s["status"] == "争议中" and not s.get("report"), "本单不可重复核验")
        require(s["hour"] < s["limit"], "已超过期限")
        affected = [s]
        split = None
        if c.method == "reuse":
            other = next(
                (
                    t
                    for t in self.j.orders.values()
                    if t.get("report", {}).get("id") == c.report
                ),
                None,
            )
            require(
                other
                and not other.get("revoked")
                and not self.revoked(c.report)
                and scope(other["source"]) == scope(s["source"])
                and other["source"] == s["source"],
                "报告不可用或范围不匹配",
            )
            report = other["report"]
        else:
            if c.method == "pool":
                require(c.authorized, "请单独授权本次核验费用")
                split = self.proposal(s, c)
                require(split["ok"], "、".join(split["issues"]))
                affected.extend(copy.deepcopy(self.j.orders[i]) for i in c.peers)
                require(
                    all(t["source"] == s["source"] for t in affected),
                    "不同来源版本不能合并",
                )
            report = dict(
                id="VR-" + digest([s["id"], c.token])[:10],
                source=s["source"],
                method=c.method,
                evidence=digest(s["source"]),
                allocation=split,
            )
        # Validate the entire batch before charging. One confirmed receipt per participant.
        for t in affected:
            t["report"] = report
            t["fee"] = split["costs"][t["id"]] if split else 0
            t["hour"] += 2 if split else 0
            t["verified"] = True
        results = []
        for t in affected[1:] + affected[:1]:
            key = c.token if t is s else "peer:" + c.token + ":" + t["id"]
            results.append(
                (
                    t,
                    3,
                    "报告确认 · " + report["id"] + " · 支出 %d 积分" % t["fee"],
                    key,
                    fp,
                )
            )
        return self.commit(results)

    def revoked(self, rid):
        return any(
            x.get("revoked") and x.get("report", {}).get("id") == rid
            for x in self.j.orders.values()
        )

    def execute(self, c):
        with self.lock:
            fp = digest(c.model_dump())
            if c.token in self.j.seen:
                old = self.j.seen[c.token]
                require(old["input"] == fp, "操作编号已用于其他请求")
                return dict(
                    order=old["order"],
                    receipt=old["receipt"],
                    title=old["title"],
                    repeated=True,
                )
            if c.op == "open":
                return self.create(c, fp)
            require(c.order in self.j.orders, "找不到订单")
            s = copy.deepcopy(self.j.orders[c.order])
            st = s["status"]
            m = s["mandate"]
            op = c.op
            reason = c.reason.strip()
            changes = []
            if op == "verify":
                return self.report(s, c, fp)
            if op == "revoke":
                require(
                    reason and s.get("report") and not s.get("revoked"),
                    "须填写有效撤回原因",
                )
                rid = s["report"]["id"]
                linked = [
                    copy.deepcopy(o)
                    for o in self.j.orders.values()
                    if o.get("report", {}).get("id") == rid and not o.get("revoked")
                ]
                changes = []
                for o in sorted(linked, key=lambda x: x["id"] == s["id"]):
                    o.update(revoked=reason, verified=False)
                    if o["held"]:
                        o["status"] = "待复核"
                    else:
                        o["recheck"] = True
                    changes.append(
                        (
                            o,
                            10,
                            "报告撤回 · " + reason,
                            c.token
                            if o["id"] == s["id"]
                            else "related:" + c.token + ":" + o["id"],
                            fp,
                        )
                    )
                return dict(self.commit(changes), affected=len(linked))
            if op == "handoff":
                require(
                    c.authorized and s["rule"] in c.supported,
                    "未授权或新客户端不支持原协议",
                )
                require(
                    c.client.strip() and c.client != s["client"], "请输入另一个客户端"
                )
                s["client"] = c.client
                k = 11
                title = "接续授权 · " + c.client + " · 保留 v" + str(s["rule"])
            elif op == "deliver":
                require(
                    st == "待交付"
                    and s["hour"] <= m["due"]
                    and m["scenario"] != "missing",
                    "无可验收交付或重复提交",
                )
                s["delivery"], s["expected"] = delivery(s)
                s["hour"] = next(
                    q["eta"] for q in s["offers"] if q["vendor"] == s["supplier"]
                )
                suspect = (
                    s["expected"] != s["delivery"]["amount"]
                    or m["scenario"] == "conflict"
                )
                s.update(
                    held=s["price"] // 3 if suspect else 0,
                    status="争议中" if suspect else "已结清",
                )
                s["paid"] = s["price"] - s["held"]
                s["limit"] = s["hour"] + s["remedyHours"]
                k = 2 if suspect else 1
                title = "交付并按项验收 · 已结算 %d 积分" % s["paid"]
                if suspect and m["scenario"] == "conflict":
                    changes.append(
                        (copy.deepcopy(s), 2, title, "delivery:" + c.token, fp)
                    )
                    k = 4
                    s["status"] = "待复核"
                    title = "双方凭证冲突，转人工复核"
            elif op == "advance":
                require(st in ("待交付", "争议中"), "当前状态不适用期限处理")
                s["hour"] += c.hours
                k = 11
                title = "演示时钟推进 %d 小时" % c.hours
                if s["hour"] >= s["limit"]:
                    if st == "待交付":
                        k = 7
                        s.update(status="全额退款", refund=s["held"], held=0)
                        title = "交付超时 · 全额退款"
                    elif (
                        s.get("verified")
                        and s["expected"] != s["delivery"]["amount"]
                        and not self.revoked(s["report"]["id"])
                    ):
                        k = 6
                        s.update(status="部分退款", refund=s["held"], held=0)
                        title = "已核实漏更且逾期未改 · 退回争议项"
                    else:
                        k = 4
                        s["status"] = "待复核"
                        title = "证据不足，暂停自动结算"
            elif op == "fix":
                require(st == "争议中" and s["hour"] < s["limit"], "不在补正期")
                s["delivery"]["amount"] = s["expected"]
                s.update(status="已结清", paid=s["price"], held=0)
                k = 5
                title = "卖方补正 · 重新验收合格"
            elif op in ("challenge", "submit"):
                require(reason and st in ("争议中", "待复核"), "请在争议期间填写依据")
                require(c.role in ["买方", "卖方"], "仅买卖双方提交申辩")
                s["statements"].append(dict(role=c.role, reason=reason, hour=s["hour"]))
                s["status"] = "待复核"
                k = 4 if st == "争议中" else 12
                title = c.role + "举证 · " + reason
            elif op in ("pay", "refund"):
                require(
                    c.role == "复核人" and st == "待复核" and len(reason) >= 4,
                    "需由指定复核人填写至少四字裁决理由",
                )
                require(s["reviewer"] == self.j.keys[2].address, "不匹配的复核人")
                k = 8 if op == "pay" else 9
                s["paid" if k == 8 else "refund"] += s["held"]
                s["held"] = 0
                s.update(status="已结清" if k == 8 else "部分退款", verdict=reason)
                title = ("复核付款" if k == 8 else "复核退款") + " · " + reason
            else:
                raise ValueError("未知操作")
            return self.commit(changes + [(s, k, title, c.token, fp)])
