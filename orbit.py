"""PactLab V2. Independent providers, bounded negotiation, signed evidence, escrow."""

import json, os, sys, time, threading, subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
import httpx
from pydantic import BaseModel, Field, ConfigDict
from ledger import Account, Journal, digest, require, BASE
from provider import MARKET, goods, encoded


class RequestPlan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    s: int = Field(ge=0, le=3)
    option: int = Field(ge=0, le=2)
    budget: int = Field(ge=1, le=10000)
    tags: list[int] = Field(max_length=3)
    mode: Literal["normal", "fault", "repair"]
    replace: bool
    exclude: list[int] = Field(max_length=2)


class Execute(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    params: RequestPlan
    key: str = Field(pattern="^[0-9a-f]{32}$")
    proof: str = Field(pattern="^[0-9a-f]{64}$")


class Prompt(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def interpret(text):
    """Opt-in language model extracts constraints only. It has no transaction tools."""
    url = os.getenv("PACT_LLM_URL", "")
    require(
        url.startswith(("http://127.0.0.1:", "http://localhost:", "https://")),
        "请先配置 PACT_LLM_URL",
    )
    token = os.getenv("PACT_LLM_KEY")
    headers = {"Authorization": "Bearer " + token} if token else {}
    schema = [{k: x[k] for k in ("name", "tags", "options")} for x in MARKET]
    guide = (
        '将需求转换为JSON，字段 s 为场景索引，option 为选项索引，tags 为必选条件索引数组，均从0开始。budget 为明确给出的整数预算。其他要求填在 note 字符串。场景不支持或未指定预算请返回 {"error":true}。仅输出 JSON。场景为'
        + json.dumps(schema, ensure_ascii=False)
    )
    try:
        res = httpx.post(
            url,
            headers=headers,
            timeout=24,
            trust_env=False,
            json={
                "model": os.getenv("PACT_MODEL", "qwen2.5:7b"),
                "temperature": 0,
                "max_tokens": 230,
                "messages": [
                    {"role": "system", "content": guide},
                    {"role": "user", "content": text},
                ],
            },
        )
        data = json.loads(
            res.raise_for_status().json()["choices"][0]["message"]["content"]
        )
        p = RequestPlan(
            **{k: data[k] for k in ("s", "option", "tags", "budget")},
            mode="normal",
            replace=False,
            exclude=[],
        )
        validate(p)
        return dict(params=p.model_dump(), note=str(data.get("note", ""))[:200])
    except Exception:
        raise ValueError(
            "模型未生成有效方案，请检查模型配置、任务范围和预算。没有交易。"
        ) from None


def validate(p):
    require(p.option < len(MARKET[p.s]["options"]), "不支持此服务")
    require(
        all(
            len(set(l)) == len(l) and all(i in range(3) for i in l)
            for l in [p.tags, p.exclude]
        ),
        "约束无效",
    )
    require(p.s >= 2 or p.mode != "repair", "不支持补正")
    require(
        not p.replace or (p.s < 2 and p.mode == "fault"),
        "改订仅限未履约的实物或旅行委托",
    )


class Actor:
    def __init__(self, i):
        self.i = i
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in (
                "SYSTEMROOT",
                "WINDIR",
                "PATH",
                "TEMP",
                "TMP",
                "LANG",
                "LD_LIBRARY_PATH",
            )
        }
        self.child = subprocess.Popen(
            [sys.executable, "-X", "utf8", str(BASE / "provider.py"), str(i)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.address = self.child.stdout.readline().strip()
        require(self.address.startswith("0x"), "服务商启动失败")

    def close(self):
        self.child.stdin.close()
        try:
            self.child.wait(2)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
        self.child.stdout.close()

    def call(self, msg):
        try:
            self.child.stdin.write(json.dumps(msg) + "\n")
            self.child.stdin.flush()
            rep = json.loads(self.child.stdout.readline())
            body = rep["payload"]
            require(
                body["request"] == msg
                and body["provider"] == self.i
                and Account.recover_message(encoded(body), signature=rep["signature"])
                == self.address,
                "回执签名校验失败",
            )
            return dict(rep, address=self.address)
        except Exception:
            raise ValueError("服务商签名或通信异常，交易已中止") from None

    def talk(self, p):
        cap = p.budget // 3 * 3
        first = self.call(dict(op="quote", s=p.s, option=p.option, round=0, bid=0))
        start = first["payload"]["result"]["ask"]
        history = [first]
        for n in range(1, 4):
            bid = min(
                cap,
                history[-1]["payload"]["result"]["ask"]
                if n == 3
                else 3 * (start * (75 + 4 * n) // 300),
            )
            r = self.call(dict(op="quote", s=p.s, option=p.option, round=n, bid=bid))
            history.append(r)
            if r["payload"]["result"]["accept"]:
                break
        return history


class Orbit:
    def __init__(self, home, mode):
        self.lock = threading.RLock()
        self.home = home
        self.mode = mode
        self.actors = []
        self.db = None

    def close(self):
        for a in self.actors:
            a.close()
        if self.db:
            self.db.db.close()

    def journal(self):
        if self.db is None:
            self.db = Journal(self.home / "orbit.db", self.mode)
        return self.db

    def plan(self, p):
        with self.lock:
            validate(p)
            if self.actors and any(a.child.poll() is not None for a in self.actors):
                for a in self.actors:
                    a.close()
                self.actors = []
            while len(self.actors) < 3:
                self.actors.append(Actor(len(self.actors)))
            with ThreadPoolExecutor(3) as pool:
                transcripts = list(pool.map(lambda a: a.talk(p), self.actors))
            bids = []
            for i, history in enumerate(transcripts):
                item = MARKET[p.s]["goods"][i]
                rounds = [
                    dict(
                        bid=h["payload"]["request"]["bid"],
                        ask=h["payload"]["result"]["ask"],
                    )
                    for h in history
                ]
                price = rounds[-1]["ask"]
                missing = [MARKET[p.s]["tags"][t] for t in p.tags if t not in item[3]]
                reason = (
                    "已排除"
                    if i in p.exclude
                    else "缺少" + "、".join(missing)
                    if missing
                    else "超预算"
                    if price > p.budget
                    else "未达成协议"
                    if not history[-1]["payload"]["result"]["accept"]
                    else ""
                )
                bids.append(dict(i=i, price=price, rounds=rounds, reason=reason))
            ranked = sorted(
                [x["i"] for x in bids if not x["reason"]],
                key=lambda i: bids[i]["price"],
            )
            decision = dict(params=p.model_dump(), bids=bids, ranked=ranked)
            return dict(**decision, proof=digest(decision), quotes=transcripts)

    def execute(self, cmd):
        with self.lock:
            j = self.journal()
            p = cmd.params
            token = cmd.key + "-0"
            fp = digest(cmd.model_dump())
            if token in j.seen:
                require(j.seen[token]["input"] == fp, "重复提交的授权不同")
                return self.result(cmd.key)
            plan = self.plan(p)
            require(cmd.proof == plan["proof"], "报价发生变化，请重新确认")
            require(plan["ranked"], "没有满足全部条件的报价")
            require(
                plan["bids"][plan["ranked"][0]]["price"] <= j.totals()["available"],
                "可用积分不足",
            )
            steps = []

            def add(order, k, title):
                steps.append((order, k, title, cmd.key + "-" + str(len(steps)), fp))

            for n, idx in enumerate(plan["ranked"][:2]):
                v = plan["bids"][idx]["price"]
                if n and (not p.replace or v > j.totals()["available"]):
                    break
                require(0 < v <= p.budget and v % 3 == 0, "报价超出授权")
                st = dict(
                    id=cmd.key + "-" + str(n),
                    job=cmd.key,
                    idx=idx,
                    at=int(time.time() * 1000),
                    price=v,
                    rule=1,
                    feeCap=0,
                    fee=0,
                    held=v,
                    paid=0,
                    refund=0,
                    status="待交付",
                    plan=plan if n == 0 else None,
                )
                add(st, 0, ("改订托管" if n else "首次托管"))

                def receive(broken):
                    evidence = self.actors[idx].call(
                        dict(
                            op="deliver",
                            s=p.s,
                            option=p.option,
                            order=st["id"],
                            broken=broken,
                        )
                    )
                    values = evidence["payload"]["result"]["items"]
                    expected = goods(p.s, p.option)
                    require(len(values) == len(expected), "交付清单结构不符")
                    return dict(
                        evidence=evidence,
                        checks=[
                            dict(expected=x, actual=y, ok=x == y)
                            for x, y in zip(expected, values)
                        ],
                    )

                check = receive(n == 0 and p.mode != "normal")
                if all(x["ok"] for x in check["checks"]):
                    add(
                        dict(st, **check, status="已结清", paid=v, held=0),
                        1,
                        "验收结清",
                    )
                    break
                if p.s < 2:
                    add(
                        dict(st, **check, status="全额退款", refund=v, held=0),
                        7,
                        "违约全退",
                    )
                    continue
                require(
                    [x["ok"] for x in check["checks"]] == [True, True, False],
                    "异常超出自动仲裁范围",
                )
                partial = dict(
                    st, **check, status="争议中", paid=2 * v // 3, held=v // 3
                )
                add(partial, 2, "按项冻结")
                if p.mode == "repair":
                    fixed = receive(False)
                    require(all(c["ok"] for c in fixed["checks"]), "补正失败")
                    add(
                        dict(partial, **fixed, status="已结清", paid=v, held=0),
                        5,
                        "补正结清",
                    )
                else:
                    add(
                        dict(partial, status="部分退款", refund=v // 3, held=0),
                        6,
                        "逾期退回",
                    )
                break
            j.batch(steps)
            return self.result(cmd.key)

    def result(self, key):
        with self.lock:
            events = [x for x in self.journal().events if x["order"]["job"] == key]
            require(events, "没有本次委托")
            steps = [
                dict(
                    title=e["title"],
                    **{
                        k: e["order"].get(k)
                        for k in (
                            "idx",
                            "status",
                            "paid",
                            "held",
                            "refund",
                            "price",
                            "checks",
                            "evidence",
                            "id",
                        )
                    },
                    receipt=dict(
                        e["receipt"],
                        hash=e["hash"],
                        proof=e["args"][3],
                        signature=e["signature"],
                    ),
                )
                for e in events
            ]
            return dict(
                key=key,
                at=events[0]["order"]["at"],
                plan=events[0]["order"]["plan"],
                steps=steps,
                mode=self.mode,
                address=self.db.address,
            )

    def summary(self):
        with self.lock:
            j = self.journal()
            records = [
                dict(
                    key=o["job"],
                    at=o["at"],
                    params=o["plan"]["params"],
                    paid=sum(
                        x["paid"] for x in j.orders.values() if x["job"] == o["job"]
                    ),
                    status=j.orders.get(o["job"] + "-1", o)["status"],
                )
                for o in reversed(j.orders.values())
                if o["plan"]
            ]
            return dict(
                records=records,
                totals=j.totals(),
                mode=self.mode,
                model=bool(os.getenv("PACT_LLM_URL")),
                address=j.address,
                count=len(j.events),
            )

    def audit(self):
        with self.lock:
            j = self.journal()
            info = j.audit()
            seen = set()
            for e in j.events:
                o = e["order"]
                group = [o["evidence"]] if o.get("evidence") else []
                if o["plan"] and o["job"] not in seen:
                    group.extend(item for r in o["plan"]["quotes"] for item in r)
                    seen.add(o["job"])
                for x in group:
                    require(
                        Account.recover_message(
                            encoded(x["payload"]), signature=x["signature"]
                        )
                        == x["address"],
                        "签名异常",
                    )
            return dict(info, providers=True)
