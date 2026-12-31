"""Repeated local operation comparison. Includes Python orchestration and signed journal writes."""

import time, json, tempfile, statistics
from pathlib import Path
from service import Market, Command, Mandate
from ledger import BASE


def run(mode, root):
    path = root / (mode + ".db")
    s = Market(path, mode)
    measurements = []

    def submit(**args):
        t = time.perf_counter()
        record = s.execute(Command(token="op-%06d" % len(measurements), **args))
        measurements.append(round(1000 * (time.perf_counter() - t), 2))
        return record["order"]["id"]

    for i in range(5):
        oid = submit(op="open", mandate=Mandate(case=f"P{101 + i}"))
        submit(op="deliver", order=oid)
        submit(op="verify", method="pool", count=100, authorized=True, order=oid)
        submit(op="advance", hours=8, order=oid)
    state = s.j.totals()
    # Simulate a corrupted local projection. Signed journal is intact.
    s.j.orders[oid] = dict(s.j.orders[oid], paid=90)
    diverged = s.j.totals() != state
    s.j.db.close()
    t = time.perf_counter()
    r = Market(path, mode)
    ok = r.j.totals() == state and r.j.audit()["ok"]
    t1 = round(1000 * (time.perf_counter() - t), 2)
    # Different failure: altered journal. Fail closed in both modes.
    r.j.run("update journal set body=replace(body,'见微数据','其他') where seq=1")
    try:
        r.j.audit()
        detected = False
    except ValueError:
        detected = True
    r.j.db.close()
    assert diverged and ok and detected
    return dict(
        actionMs=measurements,
        medianMs=statistics.median(measurements),
        rebuildMs=t1,
        restored=ok,
        signedRecordChangeDetected=detected,
        totals=state,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as t:
        results = {mode: run(mode, Path(t)) for mode in ("sql", "evm")}
    assert results["sql"]["totals"] == results["evm"]["totals"]
    print(results)
    (BASE / "results/bench.json").write_text(json.dumps(results, indent=2))
