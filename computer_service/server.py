"""HTTP + WebSocket adapter around Engine. Local only: 127.0.0.1, per-install token, Host check, no browser Origin."""
import asyncio
import hmac
import os
import secrets
import sys

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse

from . import VERSION, actions, paths
from .engine import Engine

PORT = int(os.environ.get("AVENGERS_SERVICE_PORT", "8766"))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}", "testserver"}


def load_token():
    f = paths.data_dir() / "service_token"
    if f.exists():
        t = f.read_text(encoding="utf-8").strip()
        if len(t) >= 32:
            return t
    t = secrets.token_urlsafe(32)
    f.write_text(t, encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except Exception:
        pass
    return t


def create_app(token=None, engine=None):
    token = token or load_token()
    eng = engine or Engine()
    app = FastAPI(title="AVENGERS Computer Service", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = eng

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host") not in HOSTS or request.headers.get("origin"):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return await call_next(request)

    def auth(request: Request):
        got = request.headers.get("x-avengers-token", "")
        if not hmac.compare_digest(got.encode(), token.encode()):
            raise HTTPException(status_code=401, detail="bad token")

    @app.get("/v1/health")
    def health():
        return {"ok": True, "version": VERSION, "stopped": eng.stop_flag, "names": sorted(eng.registry)}

    @app.get("/v1/actions", dependencies=[Depends(auth)])
    def list_actions():
        return [{"name": s.name, "class": s.klass, "doc": s.doc} for s in eng.registry.values()]

    @app.post("/v1/action", dependencies=[Depends(auth)])
    async def run_action(body: dict):
        return await asyncio.to_thread(eng.submit, str(body.get("action", "")), body.get("args") or {},
                                       str(body.get("agent", ""))[:40], str(body.get("mission_id", ""))[:40])

    @app.get("/v1/state", dependencies=[Depends(auth)])
    def state():
        return eng.state()

    @app.get("/v1/approvals", dependencies=[Depends(auth)])
    def approvals():
        return eng.list_pending()

    @app.get("/v1/running", dependencies=[Depends(auth)])
    def running():
        return eng.list_running()

    @app.post("/v1/approvals/{rid}/approve", dependencies=[Depends(auth)])
    async def approve(rid: str, by: str = "", wait: bool = True):
        return await asyncio.to_thread(eng.approve, rid, by[:40], wait)

    @app.post("/v1/approvals/{rid}/reject", dependencies=[Depends(auth)])
    def reject(rid: str, by: str = ""):
        return eng.reject(rid, by[:40])

    @app.post("/v1/actions/{rid}/cancel", dependencies=[Depends(auth)])
    async def cancel(rid: str, by: str = ""):
        return await asyncio.to_thread(eng.cancel, rid, by[:40])

    @app.get("/v1/actions/{rid}/wait", dependencies=[Depends(auth)])
    async def wait_for(rid: str, timeout: float = 25):
        return await asyncio.to_thread(eng.wait, rid, timeout)

    @app.post("/v1/stop", dependencies=[Depends(auth)])
    def stop():
        return eng.stop()

    @app.post("/v1/resume", dependencies=[Depends(auth)])
    def resume():
        return eng.resume()

    @app.get("/v1/grants", dependencies=[Depends(auth)])
    def grants():
        return eng.list_grants()

    @app.post("/v1/grants", dependencies=[Depends(auth)])
    def start_grant(body: dict):
        sc = body.get("scope")
        return eng.grant(sc if isinstance(sc, list) else None, body.get("minutes", 15), str(body.get("by", ""))[:40],
                         builder=body.get("builder") is True)

    @app.delete("/v1/grants", dependencies=[Depends(auth)])
    def end_grants(by: str = ""):
        return eng.revoke(None, by[:40])

    @app.get("/v1/events", dependencies=[Depends(auth)])
    def events(since: int = 0):
        return [e for e in eng.events if e["seq"] > since]

    @app.get("/v1/audit", dependencies=[Depends(auth)])
    def audit(limit: int = 50):
        return eng.audit_tail(max(1, min(limit, 500)))

    @app.websocket("/v1/stream")
    async def stream(ws: WebSocket):
        if ws.headers.get("host") not in HOSTS or ws.headers.get("origin"):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            first = await asyncio.wait_for(ws.receive_json(), 5)
        except Exception:
            await ws.close(code=1008)
            return
        if not hmac.compare_digest(str(first.get("token", "")).encode(), token.encode()):
            await ws.close(code=1008)
            return
        loop, q = asyncio.get_running_loop(), asyncio.Queue()
        push = lambda e: loop.call_soon_threadsafe(q.put_nowait, e)  # noqa: E731
        eng.listeners.append(push)
        try:
            for e in eng.events[-50:]:
                await ws.send_json(e)
            while True:
                await ws.send_json(await q.get())
        except Exception:
            pass
        finally:
            if push in eng.listeners:
                eng.listeners.remove(push)

    return app
