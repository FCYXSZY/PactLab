"""Independent check of a JSON receipt export. Compare public addresses with trusted ones first."""

from ledger import Account, ROLE, digest, encode_defunct
import json, sys
from pathlib import Path


def verify(doc):
    prev = "0" * 64
    wallets = doc["wallets"]
    seen = set()
    balances = {}
    for e in doc["events"]:
        args = e["args"]
        info = {
            k: v
            for k, v in e.items()
            if k not in ["receipt", "signature", "args", "hash"]
        }
        order = e["order"]
        if (
            args[3] != "0x" + digest(info)
            or e["prev"] != prev
            or digest(args) != e["hash"]
        ):
            raise ValueError("证据或顺序错误")
        if (
            args[0] != "0x" + digest(order["id"])
            or args[1] != "0x" + digest(e["token"])
            or e["token"] in seen
        ):
            raise ValueError("订单或幂等键错误")
        signer = Account.recover_message(
            encode_defunct(hexstr=e["hash"]), signature=e["signature"]
        )
        if signer != wallets[ROLE[args[2]]]:
            raise ValueError("操作签名不符")
        if args[2] == 0:
            terms = {
                k: order[k]
                for k in [
                    "id",
                    "mandate",
                    "source",
                    "price",
                    "supplier",
                    "rule",
                    "feeCap",
                    "remedyHours",
                    "reviewer",
                ]
            }
            if digest(terms) != order["agreement"]:
                raise ValueError("签约摘要错误")
            for role in [0, 1]:
                if (
                    Account.recover_message(
                        encode_defunct(hexstr=order["agreement"]),
                        signature=order["signatures"][role],
                    )
                    != wallets[role]
                ):
                    raise ValueError("签约人不匹配")
        prev = e["hash"]
        seen.add(e["token"])
        balances[order["id"]] = [order["held"], order["paid"], order["fee"]]
    return {
        "count": len(seen),
        "head": prev,
        "available": 10000 - sum(sum(v) for v in balances.values()),
    }


if __name__ == "__main__":
    print(verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))))
