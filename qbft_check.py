"""Run with BESU_BIN pointing at the Besu executable, no running nodes on lab ports."""

import os, tempfile, time, json
from pathlib import Path
from datetime import datetime, timezone

tmp = tempfile.TemporaryDirectory()
os.environ["PACT_NET"] = tmp.name
from network import initialize, rpc, start
from ledger import Journal


def height(i):
    return int(rpc(i, "eth_blockNumber"), 16)


def wait(check, n=100):
    for _ in range(n):
        try:
            if check():
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError("Timeout")


ps = []
if __name__ == "__main__":
    try:
        initialize()
        for i in range(4):
            ps.append(start(i))
            time.sleep(0.75)
        wait(lambda: min(height(i) for i in range(4)) > 1)
        report = dict(
            at=datetime.now(timezone.utc).isoformat(),
            validators=rpc(0, "qbft_getValidatorsByBlockNumber"),
            heights=[height(i) for i in range(4)],
        )
        j = Journal(Path(tmp.name) / "data.db", "besu")
        state = dict(
            id="QBFT-Test-1",
            status="待交付",
            price=90,
            held=90,
            paid=0,
            fee=0,
            feeCap=20,
            rule=1,
        )
        report["open"] = j.push(state, 0, "托管", "test-open", "input")["receipt"]
        ps[3].terminate()
        ps[3].wait(timeout=35)
        report["offline"] = 3
        report["before"] = height(0)
        s = dict(state, status="争议中", paid=60, held=30)
        report["deliver"] = j.push(s, 2, "按项验收", "test-deliver", "input")["receipt"]
        report["refund"] = j.push(
            dict(s, held=0, status="部分退款"), 6, "退款", "test-refund", "input"
        )["receipt"]
        report["after"] = height(0)
        report["balances"] = j.chain.balances()
        assert report["balances"] == j.totals()
        ps[3] = start(3)
        wait(lambda: height(3) >= report["after"])
        from urllib.request import urlopen, Request

        def block(i):
            req = {
                "jsonrpc": "2.0",
                "method": "eth_getBlockByNumber",
                "params": [hex(report["after"]), False],
                "id": 1,
            }
            return json.load(
                urlopen(
                    Request(
                        "http://127.0.0.1:" + str(8551 + i),
                        json.dumps(req).encode(),
                        {"Content-Type": "application/json"},
                    )
                )
            )["result"]["hash"]

        report["blockHashes"] = [block(i) for i in range(4)]
        assert len(set(report["blockHashes"])) == 1
        print(report, flush=True)
        Path("results/qbft.json").write_text(json.dumps(report, indent=2))
    finally:
        for p in ps:
            p.terminate()
        for p in ps:
            try:
                p.wait(timeout=15)
            except Exception:
                p.kill()
        tmp.cleanup()
