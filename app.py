"""PactLab: single-operator role simulator. Bind the console only to loopback."""

import json, os, sys, time, threading, webbrowser
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from contextlib import asynccontextmanager
from orbit import Orbit, Prompt, RequestPlan, Execute, interpret
from agents import CASES, Mandate, decide
from service import Command, Market
from ledger import BASE, require
from scenes import Gallery, Action, DIR


@asynccontextmanager
async def startup(app):
    mode = os.getenv("PACT_MODE", "evm")
    require(mode in ("evm", "besu", "sql"), "PACT_MODE 配置错误")
    home = Path(os.getenv("PACT_HOME", BASE / "runtime" / mode))
    home.mkdir(parents=True, exist_ok=True)
    db = Market(home / "orders.db", mode, os.getenv("PACT_DSN"))
    app.state.market = db
    app.state.gallery = Gallery(home, mode)
    app.state.orbit = Orbit(home, mode)
    yield
    app.state.orbit.close()
    app.state.gallery.close()
    db.j.db.close()


app = FastAPI(title="PactLab 可信交易实验室", version="2.0.0", lifespan=startup)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


app.mount("/scenes", StaticFiles(directory=DIR, html=True), name="scenes")


app.mount("/v2", StaticFiles(directory=BASE / "static" / "v2", html=True), name="orbit")


@app.get("/api/v2/state")
def orbit_state():
    return app.state.orbit.summary()


@app.post("/api/v2/plan")
def orbit_plan(plan: RequestPlan):
    return app.state.orbit.plan(plan)


@app.post("/api/v2/interpret")
def orbit_parse(prompt: Prompt):
    return interpret(prompt.text)


@app.post("/api/v2/run")
def orbit_run(cmd: Execute):
    return app.state.orbit.execute(cmd)


@app.get("/api/v2/history/{key}")
def orbit_history(key: str):
    return app.state.orbit.result(key)


@app.get("/api/v2/audit")
def orbit_audit():
    return app.state.orbit.audit()


@app.get("/api/scenes")
def gallery():
    return app.state.gallery.handle()


@app.post("/api/scenes")
def scenario(action: Action):
    return app.state.gallery.handle(action)


@app.middleware("http")
async def same_origin(req: Request, call_next):
    if req.method not in ("GET", "HEAD"):
        origin = req.headers.get("origin")
        if (
            origin and origin != "http://" + req.headers.get("host", "")
        ) or req.headers.get("x-pact") != "1":
            return JSONResponse({"detail": "仅接受同源实验客户端"}, status_code=403)
    res = await call_next(req)
    res.headers["Cache-Control"] = "no-store"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Referrer-Policy"] = "no-referrer"
    return res


@app.exception_handler(ValueError)
async def rejected(req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(BASE / "static/index.html")


@app.get("/.well-known/agent-card.json")
def card():
    return {
        "name": "PactLab",
        "version": "1.0",
        "purpose": "标讯历史数据采购、按项验收与核验实验",
        "protocol": "PactLab local / 非 A2A 标准实现",
        "schema": "/openapi.json",
        "rules": {"1": "交付后补正期 8 小时", "2": "交付后补正期 12 小时"},
        "headers": {"X-Pact": "1"},
        "services": [
            "/api/cases",
            "/api/quote",
            "/api/command",
            "/api/state",
            "/api/verify",
        ],
        "verification": ["free", "reuse", "pool"],
        "currency": "无现金价值积分",
        "idempotency": "token",
        "items": ["首次公告日期", "包号", "第一候选人中标金额"],
        "exception": "证据冲突转复核，超出授权拒绝操作",
    }


@app.get("/api/cases")
def cases():
    return list(CASES.values())


@app.get("/api/state")
def state():
    return app.state.market.overview()


@app.post("/api/quote")
def quotes(m: Mandate):
    return decide(m, app.state.market.overview()["totals"]["available"])


@app.post("/api/command")
def apply(c: Command):
    return app.state.market.execute(c)


@app.post("/api/preview")
def forecast(c: Command):
    a = app.state.market
    with a.lock:
        require(c.op == "verify" and c.order in a.j.orders, "未找到可核验订单")
        return a.proposal(a.j.orders[c.order], c)


@app.get("/api/export")
def export():
    a = app.state.market
    with a.lock:
        return JSONResponse(
            dict(
                contract=a.j.address,
                mode=a.j.mode,
                wallets=[k.address for k in a.j.keys],
                events=a.j.events,
            ),
            headers={"Content-Disposition": "attachment; filename=pact-events.json"},
        )


@app.get("/api/verify")
def check():
    a = app.state.market
    with a.lock:
        return a.j.audit()


@app.get("/api/results")
def results():
    return {
        k: json.loads((BASE / f"results/{k}.json").read_text(encoding="utf8"))
        for k in ["summary", "qbft", "bench"]
        if (BASE / f"results/{k}.json").is_file()
    }


@app.get("/api/csv")
def csv():
    return FileResponse(
        BASE / "results/experiments.csv", filename="pact-experiments.csv"
    )


if __name__ == "__main__":
    import uvicorn

    if "--no-browser" not in sys.argv:

        def open_page():
            from urllib.request import urlopen

            for _ in range(100):
                try:
                    with urlopen("http://127.0.0.1:8765/api/cases", timeout=1):
                        pass
                    webbrowser.open(
                        "http://127.0.0.1:8765"
                        + (
                            "/scenes/"
                            if "--scenes" in sys.argv
                            else "/"
                            if "--classic" in sys.argv
                            else "/v2/"
                        )
                    )
                    break
                except OSError:
                    time.sleep(0.4)

        threading.Thread(target=open_page, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
