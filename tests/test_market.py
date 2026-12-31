import os, tempfile, unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from pathlib import Path
from fastapi.testclient import TestClient
from app import app
from agents import Mandate, decide, share, group, CASES, delivery
from ledger import Account, encode_defunct
from service import Market, Command


def cmd(op, oid="", **kw):
    return Command(op=op, order=oid, token=uuid4().hex, **kw)


class Rules(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(decide(Mandate(), 100)["selected"], 1)
        self.assertEqual(decide(Mandate(version="history"), 100)["selected"], 0)
        for x in (Mandate(budget=80), Mandate(due=2)):
            self.assertEqual(decide(x, 100)["selected"], -1)
        self.assertEqual(decide(Mandate(), 89)["selected"], -1)

    def test_model_cannot_overspend(self):
        with patch("agents.choose_model", return_value=1):
            with self.assertRaises(ValueError):
                decide(Mandate(model="llm", budget=80), 100)

    def test_samples(self):
        self.assertEqual(len(CASES), 12)
        for s in CASES.values():
            self.assertLess(s["original"], s["date"])
            self.assertNotEqual(s["before"], s["after"])
            for version in ["history", "latest"]:
                for x in ["clean", "stale"]:
                    item, required = delivery(
                        dict(source=s, mandate=dict(scenario=x, version=version))
                    )
                    self.assertEqual(
                        item["amount"] != required, version == "latest" and x == "stale"
                    )

    def test_allocation(self):
        for n in range(1, 501):
            a = share(n)
            self.assertEqual(sum(a), 600 + 2 * n)
            self.assertLessEqual(max(a) - min(a), 1)
            self.assertEqual(max(a) <= 20, n >= 34)
        self.assertEqual(share(34), [20] * 22 + [19] * 12)
        self.assertEqual(max(share(33)), 21)

    def test_pool_conditions(self):
        m = dict(
            id="A",
            scope="p",
            remaining=3,
            cap=800,
            loss=1000,
            chance=80,
            balance=800,
            version="history",
            coverage=["history"],
        )
        self.assertTrue(group([m])["ok"])
        for k, v in [
            ("remaining", 2),
            ("balance", 500),
            ("coverage", ["latest"]),
            ("cap", 0),
            ("chance", 1),
        ]:
            self.assertFalse(group([{**m, k: v}])["ok"])
        for other in (m, dict(m, id="B", scope="q")):
            with self.assertRaises(ValueError):
                group([m, other])


class System(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "journal.db"
        self.s = Market(self.path)

    def tearDown(self):
        self.s.j.db.close()
        self.tmp.cleanup()

    def do(self, op, oid="", **kw):
        return self.s.execute(cmd(op, oid, **kw))["order"]

    def start(self, **kw):
        return self.do("open", mandate=Mandate(**kw))["id"]

    def pending(self, **kw):
        oid = self.start(**kw)
        self.do("deliver", oid)
        return oid

    def test_agreement(self):
        o = self.s.j.orders[self.start()]
        for i in range(2):
            a = Account.recover_message(
                encode_defunct(hexstr=o["agreement"]), signature=o["signatures"][i]
            )
            self.assertEqual(a, self.s.j.keys[i].address)
        self.assertTrue(self.s.j.audit()["ok"])

    def test_partial(self):
        oid = self.pending()
        self.assertEqual(self.s.j.totals()["escrow"], 30)
        self.do("verify", oid)
        self.assertEqual(self.do("advance", oid)["refund"], 30)
        self.assertEqual(
            self.s.j.chain.balances(),
            dict(available=9940, fees=0, escrow=0, released=60),
        )
        with self.assertRaises(ValueError):
            self.do("fix", oid)

    def test_same_evidence(self):
        a = self.pending(version="history")
        b = self.pending()
        self.assertEqual(self.s.j.orders[a]["status"], "已结清")
        self.assertEqual(self.do("fix", b)["paid"], 90)

    def test_non_delivery(self):
        oid = self.start(scenario="missing")
        with self.assertRaises(ValueError):
            self.do("deliver", oid)
        self.assertEqual(self.do("advance", oid, hours=6)["refund"], 90)

    def test_partial_recovery(self):
        oid = self.start(scenario="conflict")
        with patch.object(self.s.j, "confirm", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.do("deliver", oid)
        self.s.j.db.close()
        self.s = Market(self.path)
        self.assertEqual(self.s.j.orders[oid]["status"], "待复核")
        self.assertEqual(self.s.j.audit()["count"], 3)

    def test_report_linkage(self):
        a = self.pending()
        b = self.pending()
        c = self.pending(case="P102")
        r = self.do("verify", a)["report"]["id"]
        self.do("verify", b, method="reuse", report=r)
        with self.assertRaises(ValueError):
            self.do("verify", c, method="reuse", report=r)
        self.do("fix", b)
        self.do("revoke", a, reason="来源记录更换")
        self.assertTrue(self.s.j.orders[b]["recheck"])
        self.assertEqual(self.s.j.orders[a]["status"], "待复核")
        self.assertEqual(self.s.j.orders[c]["status"], "争议中")
        self.assertEqual(self.s.j.chain.balances()["released"], 210)

    def test_multiple_local(self):
        a = self.pending()
        b = self.pending()
        for count, grant in [(34, False), (33, True)]:
            with self.assertRaises(ValueError):
                self.do(
                    "verify", a, method="pool", peers=[b], count=count, authorized=grant
                )
        self.do("verify", a, method="pool", peers=[b], count=34, authorized=True)
        self.assertEqual(self.s.j.totals()["fees"], 40)
        self.assertEqual(self.s.j.orders[a]["report"], self.s.j.orders[b]["report"])
        with self.assertRaises(ValueError):
            self.do("verify", b)

    def test_handoff(self):
        a = self.start(rule=2)
        with self.assertRaises(ValueError):
            self.do("handoff", a, authorized=True, supported=[1])
        with self.assertRaises(ValueError):
            self.do("handoff", a)
        self.do("handoff", a, authorized=True)
        self.do("deliver", a)
        self.do("verify", a)
        self.assertEqual(self.do("advance", a, hours=8)["held"], 30)
        self.assertEqual(self.do("advance", a, hours=4)["refund"], 30)

    def test_review(self):
        a = self.pending(scenario="conflict")
        self.do("submit", a, role="卖方", reason="存档快照")
        with self.assertRaises(ValueError):
            self.do("pay", a, role="卖方", reason="直接付款")
        self.assertEqual(
            self.do("refund", a, role="复核人", reason="核实更正信息")["refund"], 30
        )
        with self.assertRaises(ValueError):
            self.do("pay", a, role="复核人", reason="再次付款")

    def test_no_evidence(self):
        a = self.pending()
        self.assertEqual(self.do("advance", a)["status"], "待复核")
        self.assertEqual(
            self.do("pay", a, role="复核人", reason="卖方凭证有效")["paid"], 90
        )

    def test_double_click(self):
        c = cmd("open", mandate=Mandate())
        with ThreadPoolExecutor(4) as x:
            res = list(x.map(self.s.execute, [c] * 4))
        self.assertEqual(sum(t["repeated"] for t in res), 3)
        self.assertEqual(self.s.j.totals()["escrow"], 90)
        with self.assertRaises(ValueError):
            self.s.execute(c.model_copy(update={"mandate": Mandate(rule=2)}))

    def test_contract_guards(self):
        self.pending()
        j = self.s.j
        args = list(j.events[-1]["args"])
        fn = j.chain.c.functions.applyStep(*args)
        with self.assertRaises(ValueError):
            j.chain.send(fn, 1)
        args[1] = "0x" + "12" * 32
        args[2] = 9
        with self.assertRaises(ValueError):
            j.chain.send(j.chain.c.functions.applyStep(*args), 0)
        self.assertEqual(j.chain.balances()["escrow"], 30)

    def test_tamper(self):
        self.pending()
        self.s.j.run(
            "update journal set body=replace(body, '见微数据','行知档案') where seq=1"
        )
        with self.assertRaises(ValueError):
            self.s.j.audit()
        self.s.j.db.close()
        with self.assertRaises(ValueError):
            Market(self.path)

    def test_http(self):
        with (
            patch.dict(
                os.environ,
                {"PACT_HOME": self.tmp.name, "PACT_DSN": "", "PACT_MODE": "evm"},
            ),
            TestClient(app) as t,
        ):
            self.assertEqual(t.get("/.well-known/agent-card.json").status_code, 200)
            self.assertEqual(t.post("/api/quote", json={}).status_code, 403)
            kw = dict(headers={"X-Pact": "1"})
            self.assertEqual(
                t.post("/api/quote", json={"budget": -1}, **kw).status_code, 422
            )
            self.assertEqual(
                t.post("/api/quote", json={"budget": 70}, **kw).json()["selected"], -1
            )
            self.assertEqual(t.get("/api/verify").json()["count"], 0)
