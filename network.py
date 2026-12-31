"""Local four-validator QBFT lab. Generates private, disposable credentials on first use."""

from pathlib import Path
import json, os, subprocess, sys, time, rlp
from eth_account import Account
from eth_keys import keys
from urllib.request import urlopen, Request

BASE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("PACT_NET", BASE / "runtime/qbft")).resolve()


def secret(p):
    if not p.exists():
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(
            os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
        ) as f:
            f.write(Account.create().key.hex())
    return bytes.fromhex(p.read_text().strip().removeprefix("0x"))


def initialize():
    validators = []
    peers = []
    for i in range(4):
        key = keys.PrivateKey(secret(ROOT / str(i) / "key"))
        validators.append(key.public_key.to_canonical_address())
        peers.append(f"enode://{key.public_key.to_bytes().hex()}@127.0.0.1:{30311 + i}")
    addresses = [Account.from_key(secret(ROOT / f"actor{i}")).address for i in range(4)]
    genesis = {
        "config": {
            "chainId": 29272,
            "berlinBlock": 0,
            "londonBlock": 0,
            "zeroBaseFee": True,
            "qbft": {
                "blockperiodseconds": 2,
                "epochlength": 30000,
                "requesttimeoutseconds": 4,
            },
        },
        "nonce": "0x0",
        "timestamp": "0x0",
        "gasLimit": "0x1c9c380",
        "difficulty": "0x1",
        "mixHash": "0x63746963616c2062797a616e74696e65206661756c7420746f6c6572616e6365",
        "coinbase": "0x" + "00" * 20,
        "alloc": {a[2:]: {"balance": "0x3635c9adc5dea00000"} for a in addresses},
        "extraData": "0x" + rlp.encode([bytes(32), validators, [], b"", []]).hex(),
    }
    (ROOT / "genesis.json").write_text(json.dumps(genesis))
    for i in range(4):
        (ROOT / str(i) / "static-nodes.json").write_text(
            json.dumps([p for j, p in enumerate(peers) if i != j])
        )


def rpc(i, method):
    q = json.dumps(
        dict(
            jsonrpc="2.0",
            method=method,
            params=["latest"] if method.startswith("qbft") else [],
            id=1,
        )
    )
    with urlopen(
        Request(
            f"http://127.0.0.1:{8551 + i}",
            q.encode(),
            {"Content-Type": "application/json"},
        ),
        timeout=3,
    ) as res:
        return json.load(res)["result"]


def start(i):
    exe = os.environ.get("BESU_BIN", "besu")
    folder = ROOT / str(i)
    args = [
        exe,
        "--data-path=" + str(folder),
        "--genesis-file=" + str(ROOT / "genesis.json"),
        "--p2p-host=127.0.0.1",
        "--p2p-interface=127.0.0.1",
        f"--p2p-port={30311 + i}",
        "--discovery-enabled=false",
        "--rpc-http-enabled",
        "--rpc-http-host=127.0.0.1",
        f"--rpc-http-port={8551 + i}",
        "--rpc-http-api=ETH,NET,WEB3,QBFT",
        "--min-gas-price=0",
        "--tx-pool=sequenced",
        "--logging=INFO",
    ]
    env = dict(
        os.environ, BESU_OPTS="-Xms96m -Xmx480m -XX:ActiveProcessorCount=2 -Xss1m"
    )
    with open(folder / "node.log", "a") as log:
        return subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env)


if __name__ == "__main__":
    initialize()
    if "--init" in sys.argv:
        sys.exit()
    ps = []
    try:
        for i in range(4):
            ps.append(start(i))
            time.sleep(1)
        print("启动 4 个节点，日志位于", ROOT, flush=True)
        ready = False
        while all(p.poll() is None for p in ps):
            time.sleep(3)
            if not ready:
                try:
                    if min(int(rpc(i, "eth_blockNumber"), 16) for i in range(4)) >= 2:
                        print(
                            "QBFT ready",
                            rpc(0, "qbft_getValidatorsByBlockNumber"),
                            flush=True,
                        )
                        ready = True
                except Exception:
                    pass
        raise SystemExit("节点已退出，请检查 node.log")
    except KeyboardInterrupt:
        pass
    finally:
        for p in ps:
            p.terminate()
