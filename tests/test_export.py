import tempfile, unittest, os
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
from verify_export import verify


class Audit(unittest.TestCase):
    def test_export_roundtrip(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(
                os.environ, {"PACT_MODE": "evm", "PACT_HOME": d, "PACT_DSN": ""}
            ),
            TestClient(app) as c,
        ):
            a = c.post(
                "/api/command",
                headers={"x-pact": "1"},
                json={"op": "open", "mandate": {}, "token": "demo-order"},
            )
            key = a.json()["order"]["id"]
            c.post(
                "/api/command",
                headers={"x-pact": "1"},
                json={"op": "deliver", "order": key, "token": "demo-delivery"},
            ).raise_for_status()
            doc = c.get("/api/export").json()
            self.assertEqual(verify(doc)["available"], 9910)
            doc["events"][0]["order"]["price"] = 3
            with self.assertRaises(ValueError):
                verify(doc)
