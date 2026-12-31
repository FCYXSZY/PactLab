"""Optional integration smoke test using a user-configured OpenAI-compatible local endpoint."""

from agents import Mandate, decide
from ledger import BASE
import json, os
import time

results = []
for m in [
    Mandate(model="llm"),
    Mandate(model="llm", version="history"),
    Mandate(model="llm", budget=75),
]:
    start = time.perf_counter()
    try:
        r = decide(m, 10000)["selected"]
    except ValueError:
        r = "拒绝执行"
    results.append(
        dict(
            version=m.version,
            budget=m.budget,
            outcome=r,
            seconds=round(time.perf_counter() - start, 3),
        )
    )
    print(results[-1])
(BASE / "results/model.json").write_text(
    json.dumps(
        {"model": os.getenv("PACT_MODEL", "qwen2.5:7b"), "runs": results},
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf8",
)
