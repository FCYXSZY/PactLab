import os, tempfile, unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
from scenes import offer, Params


class SceneTests(unittest.TestCase):
    def test_decisions(self):
        p = Params(s=0, target=0, budget=3000, date="2027-03-18", floor=84, tags=[])
        self.assertEqual(offer(p)[1], 1650)
        p.tags = ["直飞", "近车站", "含导览"]
        self.assertEqual(offer(p)[1], 2490)
        p.budget = 2000
        with self.assertRaises(ValueError):
            offer(p)
        p.s, p.target, p.tags, p.budget = 2, 18, [], 75
        with self.assertRaises(ValueError):
            offer(p)
        p.s, p.target, p.tags, p.budget = 1, -1, ["主动降噪"], 500
        self.assertEqual(offer(p)[1], 399)

    def test_evm_scenes(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, PACT_HOME=d, PACT_MODE="evm", PACT_DSN=""),
        ):
            with TestClient(app) as c:
                self.assertEqual(c.get("/scenes/").status_code, 200)
                self.assertEqual(c.get("/api/scenes").json()["orders"], [])

                def send(a, status=200, **params):
                    r = c.post(
                        "/api/scenes",
                        json=dict(id=oid, action=a, **params),
                        headers={"X-Pact": "1"},
                    )
                    self.assertEqual(r.status_code, status, r.text[:180])
                    if status == 200:
                        return r.json()["orders"][0]

                for n, (s, v, actions) in enumerate(
                    [
                        (0, 2490, ["issue"]),
                        (1, 459, ["accept"]),
                        (2, 84, ["issue", "refund"]),
                        (3, 90, ["issue", "fix"]),
                    ]
                ):
                    oid = f"HQ-{n:08X}"
                    p = dict(
                        s=s,
                        target=[0, -1, 18, -1][s],
                        tags=[
                            ["直飞", "近车站", "含导览"],
                            ["主动降噪", "次日达"],
                            [],
                            ["原文链接", "新旧对照"],
                        ][s],
                        budget=3000,
                        date="2027-03-18",
                        floor=84,
                    )
                    send("open", 422, params=p, price=1)
                    send("open", 409, params=dict(p, budget=1))
                    self.assertEqual(send("open", params=p)["held"], v)
                    self.assertEqual(len(send("open", params=p)["events"]), 1)
                    for act in actions:
                        o = send(act)
                        self.assertTrue(o["events"][-1]["tx"].startswith("0x"))
                        self.assertEqual(v, o["paid"] + o["held"] + o["refund"])
                        if act == "issue" and s >= 2:
                            self.assertEqual(o["held"], v // 3)
                    self.assertEqual(o["refund"], [2490, 0, 28, 0][s])
                    send("accept" if s != 1 else "issue", 409)
                j = app.state.gallery.j
                self.assertEqual(j.audit()["count"], 10)
                self.assertEqual(j.totals()["available"], 9395)
            with TestClient(app) as c:
                self.assertEqual(len(c.get("/api/scenes").json()["orders"]), 4)
                self.assertTrue(app.state.gallery.j.audit()["ok"])
