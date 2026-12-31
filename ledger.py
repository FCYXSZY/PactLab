"""Append-only local journal with a single writer. Confirmations are projections, not evidence of delivery quality."""

import json, hashlib, sqlite3, time
from pathlib import Path
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3, EthereumTesterProvider
from web3.middleware import ExtraDataToPOAMiddleware
from network import ROOT, BASE, secret


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(obj):
    return hashlib.sha256(canon(obj).encode()).hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


ROLE = [0, 1, 1, 3, 0, 1, 0, 0, 2, 2, 3, 0, 0]
STATUS = ["", "待交付", "争议中", "待复核", "已结清", "部分退款", "全额退款"]
ART = json.loads((BASE / "contracts/Trade.json").read_text())


class Chain:
    def __init__(self, besu=False, address=None):
        self.besu = besu
        if besu:
            self.w = Web3(
                Web3.HTTPProvider(
                    "http://127.0.0.1:8551", request_kwargs={"timeout": 5}
                )
            )
            self.w.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
            require(self.w.eth.chain_id == 29272, "请先启动本地 QBFT 网络")
            self.keys = [
                Account.from_key((ROOT / f"actor{i}").read_text().strip())
                for i in range(4)
            ]
        else:
            self.w = Web3(EthereumTesterProvider())
            self.keys = [
                Account.from_key(k.to_bytes())
                for k in self.w.provider.ethereum_tester.backend.account_keys[:4]
            ]
        self.actors = [k.address for k in self.keys]
        if not address or not besu:
            factory = self.w.eth.contract(abi=ART["abi"], bytecode=ART["bytecode"])
            address = self.send(factory.constructor(self.actors), 0).contractAddress
        self.c = self.w.eth.contract(address=address, abi=ART["abi"])
        require(self.c.functions.actors(0).call() == self.actors[0], "链与凭据不匹配")

    def send(self, fn, role):
        wallet = self.keys[role]
        tx = fn.build_transaction(
            {
                "from": wallet.address,
                "chainId": self.w.eth.chain_id,
                "nonce": self.w.eth.get_transaction_count(wallet.address, "pending"),
                "gas": 4000000,
                "gasPrice": 0 if self.besu else 2000000000,
            }
        )
        ref = self.w.eth.send_raw_transaction(
            wallet.sign_transaction(tx).raw_transaction
        )
        receipt = self.w.eth.wait_for_transaction_receipt(
            ref, timeout=35, poll_latency=0.2
        )
        require(receipt.status == 1, "合约拒绝交易，检查状态、调用者或重复请求")
        return receipt

    def commit(self, e):
        t = time.perf_counter()
        a = e["args"]
        fn = self.c.functions.applyStep(*a)
        op = a[1]
        if self.c.functions.executed(op).call():
            logs = self.c.events.Change().get_logs(
                from_block=0, argument_filters={"op": bytes.fromhex(op[2:])}
            )
            require(
                len(logs) == 1 and logs[0].args.proof.hex() == a[3][2:],
                "同一操作存在冲突",
            )
            r = self.w.eth.get_transaction_receipt(logs[0].transactionHash)
        else:
            r = self.send(fn, ROLE[a[2]])
        log = self.c.events.Change().process_receipt(r)[0].args
        require(
            log.proof.hex() == a[3][2:] and STATUS[log.status] == e["order"]["status"],
            "链上状态不一致",
        )
        return dict(
            tx=Web3.to_hex(r.transactionHash),
            height=r.blockNumber,
            gas=r.gasUsed,
            blockHash=Web3.to_hex(r.blockHash),
            ms=round((time.perf_counter() - t) * 1000, 1),
        )

    def balances(self):
        return {
            k: getattr(self.c.functions, k)().call()
            for k in ["available", "escrow", "released", "fees"]
        }


class Journal:
    def __init__(self, path, mode="evm", dsn=None):
        self.mode = mode
        self.pg = bool(dsn)
        if self.pg:
            import psycopg

            self.db = psycopg.connect(dsn, autocommit=True)
            require(
                self.db.execute("select pg_try_advisory_lock(29272)").fetchone()[0],
                "已有运行实例",
            )
        else:
            self.db = sqlite3.connect(
                str(path), check_same_thread=False, isolation_level=None
            )
            self.db.execute("pragma journal_mode=WAL")
        self.run(
            "create table if not exists journal(seq integer primary key, token text unique, body text not null, receipt text)"
        )
        self.run("create table if not exists meta(k text primary key,v text)")
        meta = dict(self.run("select k,v from meta").fetchall())
        require(meta.get("mode", mode) == mode, "数据目录属于另一模式")
        self.chain = (
            Chain(mode == "besu", meta.get("address")) if mode != "sql" else None
        )
        self.keys = (
            self.chain.keys
            if self.chain
            else [
                Account.from_key(secret(Path(path).parent / f"sql-{i}"))
                for i in range(4)
            ]
        )
        self.address = self.chain.c.address if self.chain else "SQL"
        if not meta:
            self.run(
                "insert into meta values('mode',?),('address',?)", (mode, self.address)
            )
        self.events = []
        self.orders = {}
        self.seen = {}
        self.failed = False
        for seq, token, raw, r in self.run(
            "select * from journal order by seq"
        ).fetchall():
            e = json.loads(raw)
            require(
                seq == len(self.events) + 1 and token == e["token"] and self.valid(e),
                "回执签名或事件链异常，停止启动",
            )
            if self.mode == "evm" or not r:
                self.confirm(e, seq)
            else:
                self.project(e, json.loads(r))
        if self.chain:
            require(self.totals() == self.chain.balances(), "链与索引不匹配")

    def run(self, sql, p=()):
        return self.db.execute(sql.replace("?", "%s") if self.pg else sql, p)

    def totals(self):
        held = paid = fees = 0
        for s in self.orders.values():
            held += s["held"]
            paid += s["paid"]
            fees += s["fee"]
        return dict(
            available=10000 - held - paid - fees, escrow=held, released=paid, fees=fees
        )

    def valid(self, e, prev=None):
        a = e["args"]
        return (
            e["prev"]
            == (
                prev
                if prev is not None
                else (self.events[-1]["hash"] if self.events else "0" * 64)
            )
            and a[3]
            == "0x"
            + digest(
                {
                    k: v
                    for k, v in e.items()
                    if k not in ["args", "signature", "hash", "receipt"]
                }
            )
            and e["hash"] == digest(a)
            and Account.recover_message(
                encode_defunct(hexstr=e["hash"]), signature=e["signature"]
            )
            == self.keys[ROLE[a[2]]].address
        )

    def project(self, e, r):
        e["receipt"] = r
        self.events.append(e)
        self.orders[e["order"]["id"]] = e["order"]
        self.seen[e["token"]] = e

    def confirm(self, e, n):
        r = (
            self.chain.commit(e)
            if self.chain
            else dict(tx="SQL-" + e["hash"], height=n, gas=0, ms=0)
        )
        self.run("update journal set receipt=? where seq=?", (canon(r), n))
        self.project(e, r)

    def push(self, *args):
        return self.batch([args])[-1]

    def batch(self, steps):
        """Persist all signed intentions together. Recover incomplete confirmations in order."""
        require(not self.failed, "待确认交易，请重启恢复")
        prev = self.events[-1]["hash"] if self.events else "0" * 64
        start = len(self.events) + 1
        items = []
        for s, k, title, token, fp in steps:
            e = dict(order=s, title=title, token=token, input=fp, prev=prev)
            amount = s["price"] if k == 0 else (s["fee"] if k == 3 else 0)
            a = [
                "0x" + digest(s["id"]),
                "0x" + digest(token),
                k,
                "0x" + digest(e),
                amount,
                s["feeCap"],
                s["rule"],
            ]
            e.update(args=a, hash=digest(a))
            e["signature"] = Web3.to_hex(
                self.keys[ROLE[k]]
                .sign_message(encode_defunct(hexstr=e["hash"]))
                .signature
            )
            items.append(e)
            prev = e["hash"]
        self.run("BEGIN")
        try:
            for n, e in enumerate(items, start):
                self.run(
                    "insert into journal values(?,?,?,NULL)", (n, e["token"], canon(e))
                )
            self.run("COMMIT")
        except Exception:
            self.run("ROLLBACK")
            raise
        try:
            for n, e in enumerate(items, start):
                self.confirm(e, n)
        except Exception:
            self.failed = True
            raise
        return items

    def audit(self):
        prev = "0" * 64
        rows = self.run(
            "select seq,token,body,receipt from journal order by seq"
        ).fetchall()
        require(len(rows) == len(self.events), "索引条数不一致")
        for n, token, raw, r in rows:
            e = json.loads(raw)
            require(
                e["token"] == token and self.valid(e, prev),
                "签名、摘要或事件链校验失败",
            )
            require(
                dict(e, receipt=json.loads(r)) == self.events[n - 1],
                "磁盘与内存索引不一致",
            )
            prev = e["hash"]
        if self.chain:
            require(self.chain.balances() == self.totals(), "余额不一致")
            for s in self.orders.values():
                latest = next(
                    e for e in reversed(self.events) if e["order"]["id"] == s["id"]
                )
                deal = self.chain.c.functions.deals(latest["args"][0]).call()
                require(
                    "0x" + deal[-1].hex() == latest["args"][3], "最新订单摘要与链不符"
                )
        return dict(count=len(rows), last=prev, chain=bool(self.chain), ok=True)
