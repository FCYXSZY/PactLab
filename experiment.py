"""Discrete simulation only. No real money, empirical buyers or network throughput inferred."""

import random, csv, json
from collections import defaultdict
from agents import CASES, delivery, scope, group
from ledger import BASE

OUT = BASE / "results"
GROUPS = ["甲 · 逐单核验", "乙 · 平台内合并", "丙 · 跨平台数据库", "丁 · 跨平台区块链"]
SCENARIOS = {
    "同源标准": (600, 1, 8, False),
    "报告可复用": (600, 1, 8, True),
    "紧迫时限": (600, 1, 4, False),
    "半数同源": (600, 0.5, 8, False),
    "低报价": (180, 1, 8, False),
    "逐单低价": (12, 1, 8, False),
}


def batch(project, n, seed, scenario, strategy):
    f, ratio, limit, reuse = SCENARIOS[scenario]
    rng = random.Random(seed + int(project["id"][1:]) * 100)
    source = scope(project)
    cohorts = defaultdict(list)
    # One stale item per simulated order, with a paired conforming historical control.
    seq = list(range(n))
    rng.shuffle(seq)
    for rank, i in enumerate(seq):
        arrival = rank * 3 // n
        tag = source if i < round(n * ratio) else str(i)
        platform = i % 5
        key = (tag, i if strategy == 0 else platform if strategy == 1 else 0)
        cohorts[key].append(
            dict(
                id=f"T{i:03}",
                scope=tag,
                cap=20,
                balance=1000,
                loss=30,
                chance=90,
                remaining=limit + arrival,
                version="latest",
                coverage=["history", "latest"],
            )
        )
    corrected = fee = late = wrong = 0
    for members in cohorts.values():
        if reuse:
            eligible = members
        else:
            # One purchase decision at hour 3. A report needs two hours plus one for appeal.
            eligible = [x for x in members if x["remaining"] - 3 >= 3]
            late += len(members) - len(eligible)
            if not eligible:
                continue
            plan = group(eligible, f, 2, window_hours=6)
            if not plan["ok"]:
                continue
            fee += plan["total"]
        got, new = delivery(
            dict(source=project, mandate={"version": "latest", "scenario": "stale"})
        )
        old, history = delivery(
            dict(source=project, mandate={"version": "history", "scenario": "stale"})
        )
        corrected += len(eligible) * int(
            got["amount"] != new and new == project["after"]
        )
        wrong += len(eligible) * int(old["amount"] != history)
    return [corrected, wrong, late, fee]


def run():
    OUT.mkdir(exist_ok=True)
    table = defaultdict(list)
    with (OUT / "experiments.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(
            [
                "项目",
                "划分",
                "场景",
                "订单数",
                "顺序",
                "组别",
                "正确补救数",
                "合格误退数",
                "超时数",
                "支出",
                "有效补救率",
                "合格误退率",
                "单位补救成本",
            ]
        )
        for q in CASES.values():
            for n in [1, 20, 33, 34, 100]:
                for scenario in SCENARIOS:
                    for seed in range(10):
                        for k, g in enumerate(GROUPS):
                            ok, err, late, fee = batch(q, n, seed, scenario, k)
                            w.writerow(
                                [
                                    q["id"],
                                    q["split"],
                                    scenario,
                                    n,
                                    seed,
                                    g,
                                    ok,
                                    err,
                                    late,
                                    fee,
                                    ok / n,
                                    err / n,
                                    fee / ok if ok else "NA",
                                ]
                            )
                            if scenario == "同源标准":
                                table[n, k].append((ok, err, fee))
    result = {}
    for n in [1, 20, 33, 34, 100]:
        result[n] = []
        for k, g in enumerate(GROUPS):
            a, b, c = map(sum, zip(*table[n, k]))
            d = n * len(table[n, k])
            result[n].append(
                dict(
                    group=g,
                    rate=round(100 * a / d, 2),
                    falseRate=round(100 * b / d, 2),
                    cost=round(c / a, 3) if a else None,
                )
            )
    (OUT / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(result[100])


if __name__ == "__main__":
    run()
