import os, tempfile, unittest
from uuid import uuid4
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
from provider import MARKET


class OrbitTest(unittest.TestCase):
    def test_real_providers_and_escrow(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, PACT_HOME=d, PACT_MODE="evm", PACT_DSN=""),
        ):
            with TestClient(app, headers={"X-Pact": "1"}) as c:

                def post(path, data, status=200):
                    r = c.post("/api/v2/" + path, json=data)
                    self.assertEqual(r.status_code, status, r.text[:280])
                    return r.json()

                for s, mode, expected in [
                    (0, "fault", 2598),
                    (1, "normal", 459),
                    (2, "repair", 84),
                    (3, "fault", 60),
                ]:
                    p = dict(
                        s=s,
                        mode=mode,
                        tags=[0, 1],
                        exclude=[],
                        option=0,
                        budget=MARKET[s]["budget"],
                        replace=s == 0,
                    )
                    plan = post("plan", p)
                    self.assertEqual(plan["ranked"], [0, 1])
                    self.assertEqual(
                        len(set(r[0]["address"] for r in plan["quotes"])), 3
                    )
                    cmd = dict(key=uuid4().hex, proof=plan["proof"], params=p)
                    post("run", dict(cmd, params=dict(p, budget=1)), 409)
                    post("run", dict(cmd, price=3), 422)
                    job = post("run", cmd)
                    self.assertEqual(job, post("run", cmd))
                    self.assertEqual(job["steps"][-1]["paid"], expected)
                    for st in job["steps"]:
                        self.assertTrue(st["receipt"]["tx"].startswith("0x"))
                        self.assertEqual(
                            st["price"], st["paid"] + st["held"] + st["refund"]
                        )
                    if s == 0:
                        self.assertEqual(
                            [x["refund"] for x in job["steps"]], [0, 2490, 0, 0]
                        )
                post("plan", dict(p, option=2), 409)
                self.assertFalse(post("plan", dict(p, budget=5))["ranked"])
                self.assertEqual(
                    c.get("/api/v2/state").json()["totals"]["available"], 6799
                )
                self.assertEqual(c.get("/api/v2/audit").json()["count"], 12)
                self.assertEqual(
                    len(set(a.child.pid for a in app.state.orbit.actors)), 3
                )
            with TestClient(app) as c:
                self.assertEqual(len(c.get("/api/v2/state").json()["records"]), 4)
                self.assertTrue(c.get("/api/v2/audit").json()["ok"])
                self.assertEqual(
                    c.get("/api/v2/history/" + cmd["key"]).json()["steps"][-1][
                        "refund"
                    ],
                    30,
                )
                self.assertEqual(c.post("/api/v2/run", json=cmd).status_code, 403)

    def test_seller_must_accept_and_limit_holds(self):
        from orbit import Orbit, RequestPlan, Execute
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            b = Orbit(Path(d), "sql")
            try:
                for s, m in enumerate(MARKET):
                    for o in range(len(m["options"])):
                        for cap in [1, m["budget"], 10000]:
                            p = RequestPlan(
                                s=s,
                                option=o,
                                budget=cap,
                                tags=[],
                                exclude=[],
                                mode="normal",
                                replace=False,
                            )
                            plan = b.plan(p)
                            for i in plan["ranked"]:
                                response = plan["quotes"][i][-1]["payload"]
                                self.assertTrue(response["result"]["accept"])
                                self.assertLessEqual(response["result"]["ask"], cap)
                                self.assertEqual(
                                    plan["bids"][i]["price"], response["result"]["ask"]
                                )
                p = RequestPlan(
                    s=0,
                    option=0,
                    budget=2500,
                    tags=[0, 1],
                    exclude=[],
                    mode="fault",
                    replace=True,
                )
                result = b.execute(
                    Execute(params=p, key=uuid4().hex, proof=b.plan(p)["proof"])
                )
                self.assertEqual(len(result["steps"]), 2)
                self.assertEqual(b.summary()["totals"]["available"], 10000)
            finally:
                b.close()

    def test_llm_parser_and_validation(self):
        from orbit import interpret

        with (
            patch.dict(
                os.environ, PACT_LLM_URL="http://localhost:11434/v1/chat/completions"
            ),
            patch("orbit.httpx.post") as ask,
        ):
            out = ask.return_value.raise_for_status.return_value.json
            out.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": '{"s":1,"budget":500,"option":0,"tags":[0,1]}'
                        }
                    }
                ]
            }
            self.assertEqual(interpret("买耳机")["params"]["budget"], 500)
            out.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": '{"s":1,"budget":50000,"option":0,"tags":[0,1]}'
                        }
                    }
                ]
            }
            with self.assertRaises(ValueError):
                interpret("买耳机")
