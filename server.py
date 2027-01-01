"""The website and its API. Storage and the GPU job are passed in, so it runs without Modal in tests."""
import asyncio
import hmac
import secrets
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles

CHUNK = 2 * 1024 * 1024
MAX_CHUNKS = 250  # 500 MB
KEEP_SECONDS = 24 * 3600
FAILED = "התמלול נכשל. אפשר לנסות שוב."


def forget(store, job):
    """Delete every trace of a job: the recording's pieces and the transcript."""
    info = store.pop(f"{job}/info", None)
    for i in range(info["chunks"] if info else 0):
        store.pop(f"{job}/{i}", None)
    store.pop(f"{job}/state", None)


def forget_old(store):
    for key in list(store.keys()):
        if key.endswith("/info"):
            info = store.get(key)
            if info and time.time() - info["created"] > KEEP_SECONDS:
                forget(store, key.removesuffix("/info"))


def run_job(store, job, work):
    """Runs on the GPU machine. work(path, speakers, report) returns the transcript."""
    import tempfile

    info = store.get(f"{job}/info")
    if info is None:
        return

    def report(stage, progress=0.0):
        store[f"{job}/state"] = {"stage": stage, "progress": progress}

    try:
        with tempfile.NamedTemporaryFile() as f:
            for i in range(info["chunks"]):
                f.write(store.get(f"{job}/{i}"))
            f.flush()
            state = {"stage": "done", "transcript": work(f.name, info["speakers"], report)}
    except ValueError as e:  # a message meant for the user, such as an unreadable file
        state = {"stage": "error", "message": str(e)}
    except Exception as e:
        # The type only: the message could contain private content, and this goes to the log.
        print("job failed:", type(e).__name__)
        state = {"stage": "error", "message": FAILED}
    for i in range(info["chunks"]):
        store.pop(f"{job}/{i}", None)
    # If the user cancelled meanwhile, leave nothing behind.
    if f"{job}/info" in store:
        store[f"{job}/state"] = state


def create_app(store, start, crashed, password):
    """start(job) launches the GPU job and returns its id; crashed(id) tells whether it died."""
    if len(password) < 8:
        raise ValueError("APP_PASSWORD must have at least 8 characters")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        return response

    async def signed_in(authorization: str = Header("")):
        if not hmac.compare_digest(authorization.encode(), f"Bearer {password.encode().hex()}".encode()):
            await asyncio.sleep(1)  # slows down guessing
            raise HTTPException(401)

    def info_of(job):
        info = store.get(f"{job}/info")
        if info is None:
            raise HTTPException(404)
        return info

    guard = [Depends(signed_in)]

    @app.get("/api/me", dependencies=guard)
    def me():
        return {"ok": True}

    @app.post("/api/jobs", dependencies=guard)
    def create(speakers: int, chunks: int):
        if not 1 <= speakers <= 6 or not 1 <= chunks <= MAX_CHUNKS:
            raise HTTPException(422)
        job = secrets.token_urlsafe(16)
        store[f"{job}/info"] = {"speakers": speakers, "chunks": chunks, "created": time.time(), "call": None}
        return {"job": job}

    @app.put("/api/jobs/{job}/{index}", dependencies=guard)
    async def upload(job: str, index: int, request: Request):
        info = await asyncio.to_thread(info_of, job)
        if info["call"] or not 0 <= index < info["chunks"]:
            raise HTTPException(409)
        body = bytearray()
        async for part in request.stream():
            body += part
            if len(body) > CHUNK:
                raise HTTPException(413)
        await asyncio.to_thread(store.__setitem__, f"{job}/{index}", bytes(body))
        return {"ok": True}

    @app.post("/api/jobs/{job}/start", dependencies=guard)
    def begin(job: str):
        info = info_of(job)
        if not info["call"]:  # a retried request must not start a second job
            if any(f"{job}/{i}" not in store for i in range(info["chunks"])):
                raise HTTPException(409)
            store[f"{job}/state"] = {"stage": "waiting", "progress": 0}
            store[f"{job}/info"] = {**info, "call": start(job)}
        return {"ok": True}

    @app.get("/api/jobs/{job}", dependencies=guard)
    def status(job: str):
        info = info_of(job)
        state = store.get(f"{job}/state") or {"stage": "uploading", "progress": 0}
        if state["stage"] not in ("done", "error", "uploading") and info["call"] and crashed(info["call"]):
            # It may have finished between the two reads.
            latest = store.get(f"{job}/state")
            state = latest if latest and latest["stage"] in ("done", "error") else {"stage": "error", "message": FAILED}
        return state

    @app.delete("/api/jobs/{job}", dependencies=guard)
    def delete(job: str):
        forget(store, job)
        return {"ok": True}

    app.mount("/", StaticFiles(directory=Path(__file__).parent / "site", html=True))
    return app
