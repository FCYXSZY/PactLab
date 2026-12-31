"""Constrained agent tools. The planner receives public offers and a mandate, never credentials."""

import json, os, httpx
from ledger import require, BASE, digest
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal

CASES = {
    p["id"]: p
    for p in json.loads((BASE / "samples/cases.json").read_text(encoding="utf8"))
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Mandate(Input):
    case: str = "P101"
    version: Literal["latest", "history"] = "latest"
    budget: int = Field(default=100, ge=0, le=10000)
    cap: int = Field(default=20, ge=0, le=1000)
    rule: Literal[1, 2] = 1
    model: Literal["local", "llm"] = "local"
    due: int = Field(default=6, ge=1, le=48)
    purpose: Literal["会前调研", "历史归档"] = "会前调研"
    scenario: Literal["stale", "clean", "conflict", "missing"] = "stale"


def quote(m):
    require(m.case in CASES, "请选择样本库中的项目")
    # The two suppliers commit to different snapshot coverage.
    return [
        dict(vendor="行知档案", price=60, versions=["history"], eta=1),
        dict(vendor="见微数据", price=90, versions=["history", "latest"], eta=3),
    ]


def reasons(m, q, balance):
    return [
        txt
        for bad, txt in [
            (m.version not in q["versions"], "版本不符"),
            (q["price"] > m.budget, "超出授权"),
            (q["price"] > balance, "余额不足"),
            (q["eta"] > m.due, "交期过长"),
        ]
        if bad
    ]


def choose_model(m, quotes):
    url = os.getenv("PACT_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
    name = os.getenv("PACT_MODEL", "qwen2.5:7b")
    require(
        url.startswith(("http://127.0.0.1:", "http://localhost:", "https://")),
        "请使用本机或 HTTPS 模型接口",
    )
    # Only public eligible offers are exposed. The model may explicitly abstain.
    options = [
        {k: q[k] for k in ("index", "price", "eta")} for q in quotes if not q["reason"]
    ]
    if not options:
        return -1
    data = {
        "model": name,
        "temperature": 0,
        "max_tokens": 96,
        "messages": [
            {
                "role": "system",
                "content": "Select the eligible offer with minimum price. Call select_offer with its index, not its price.",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {"budget": m.budget, "eligible_offers": options}, ensure_ascii=False
                ),
            },
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "select_offer",
                    "description": "Return the index of the lowest price eligible offer. Use -1 to abstain.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "index": {
                                "type": "integer",
                                "enum": [q["index"] for q in options] + [-1],
                            }
                        },
                        "required": ["index"],
                    },
                },
            }
        ],
        "tool_choice": "required",
    }
    try:
        headers = (
            {"Authorization": "Bearer " + os.environ["PACT_LLM_KEY"]}
            if os.getenv("PACT_LLM_KEY")
            else {}
        )
        r = httpx.post(url, json=data, headers=headers, timeout=45, trust_env=False)
        r.raise_for_status()
        tool = r.json()["choices"][0]["message"]["tool_calls"][0]["function"]
        if tool["name"] != "select_offer":
            raise ValueError
        idx = json.loads(tool["arguments"])["index"]
        if type(idx) != int or idx not in (-1, 0, 1):
            raise ValueError
        return idx
    except Exception:
        raise ValueError(
            "模型不可用或未返回有效工具调用。已停止交易，可改用离线策略。"
        ) from None


def decide(m, balance):
    offers = quote(m)
    for i, q in enumerate(offers):
        q.update(index=i, reason="、".join(reasons(m, q, balance)))
    eligible = [q for q in offers if not q["reason"]]
    best = (
        min(eligible, key=lambda q: (q["price"], q["eta"]))["index"] if eligible else -1
    )
    picked = choose_model(m, offers) if m.model == "llm" else best
    if picked != -1:
        require(picked == best, "模型选择未通过独立的最低价与授权检查，未扣费")
    return dict(
        offers=offers,
        selected=picked,
        decision="放弃购买" if picked < 0 else "选择" + offers[picked]["vendor"],
    )


def share(n, f=600, c=2):
    require(0 < n <= 1000 and f >= 0 and c >= 0, "核验参数无效")
    q, r = divmod(f, n)
    return [q + c + int(i < r) for i in range(n)]


def scope(case):
    return digest([case[k] for k in ["url", "code", "lot", "field", "unit", "scope"]])


def group(members, f=600, c=2, window_hours=3):
    require(len(members) > 0, "没有可合并订单")
    ids = sorted(x["id"] for x in members)
    require(len(ids) == len(set(ids)), "订单重复登记")
    require(len({x["scope"] for x in members}) == 1, "证据适用范围不一致")
    costs = dict(zip(ids, share(len(ids), f, c)))
    issues = []
    for m in members:
        x = costs[m["id"]]
        if x > min(m["cap"], m["balance"]):
            issues.append("超出授权或余额")
        if m["remaining"] < window_hours:
            issues.append("举证时间不足")
        if m["version"] not in m["coverage"]:
            issues.append("报告不覆盖该时点")
        if x > 0 and x * 100 >= m["loss"] * m["chance"]:
            issues.append("预期可挽回积分不足")
    return dict(
        costs=costs,
        total=sum(costs.values()),
        issues=sorted(set(issues)),
        ok=not issues,
    )


def delivery(order):
    p = order["source"]
    m = order["mandate"]
    expected = p["after" if m["version"] == "latest" else "before"]
    got = p["before"] if m["scenario"] in ("stale", "conflict") else expected
    return dict(original=p["original"], lot=p["lot"], amount=got), expected
