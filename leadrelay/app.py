import asyncio
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .config import Settings
from .db import DB
from .providers import Providers
from .engine import Engine

log = logging.getLogger("leadrelay")
STATIC = Path(__file__).parent / "static"

class Incoming(BaseModel):
    sid: str = Field(min_length=1, max_length=100)
    phone: str = Field(pattern=r"^\+[1-9]\d{7,14}$")
    body: str = Field(min_length=1, max_length=1600)
    @field_validator("sid", "body")
    @classmethod
    def nonblank(cls, v):
        if not v.strip():
            raise ValueError("Must not be blank")
        return v.strip()

class Fault(BaseModel):
    fail_ai: int = Field(default=0, ge=0, le=3)
    ambiguous_sms: bool = False


def create_app(settings=None, db=None, providers=None, run_worker=True):
    s = settings or Settings.load()
    db = db or DB(s.database_url)
    providers = providers or Providers(s)
    engine = Engine(db, providers)
    gate = Lock()

    def work():
        with gate:
            return engine.tick()

    async def loop(stop):
        while not stop.is_set():
            try:
                await asyncio.to_thread(work)
            except Exception:
                log.exception("Worker tick failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=.35)
            except asyncio.TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(app):
        db.init()
        db.recover()
        stop = asyncio.Event()
        task = asyncio.create_task(loop(stop)) if run_worker else None
        yield
        stop.set()
        if task:
            await task
        providers.close()

    app = FastAPI(title="LeadRelay AI", version="1.0.0", lifespan=lifespan,
                  docs_url="/docs" if s.mode=="demo" else None,
                  redoc_url=None, openapi_url="/openapi.json" if s.mode=="demo" else None)
    app.state.db = db
    app.state.engine = engine

    def demo_only():
        if s.mode != "demo":
            raise HTTPException(404, "Not found")

    @app.get("/health")
    def health():
        return {"status":"ok", "mode":s.mode, "database":"postgresql" if db.pg else "sqlite"}

    @app.post("/webhooks/twilio")
    async def twilio(request: Request):
        if s.mode != "live":
            raise HTTPException(404, "Use /api/inbound in sandbox mode")
        # Validate with official Twilio SDK; use exact public callback URL, not proxy headers.
        from twilio.request_validator import RequestValidator
        form = await request.form()
        if not RequestValidator(s.auth_token).validate(
            s.public_webhook_url, form, request.headers.get("X-Twilio-Signature", "")
        ):
            raise HTTPException(403, "Invalid signature")
        try:
            incoming = Incoming(sid=form.get("MessageSid"),phone=form.get("From"),body=form.get("Body"))
        except ValueError:
            raise HTTPException(422,"Invalid inbound message") from None
        await asyncio.to_thread(db.receive,incoming.sid,incoming.phone,incoming.body)
        # ACK after durable persistence, not after slow AI processing.
        return Response("<Response/>", media_type="application/xml")

    @app.post("/api/inbound")
    def inbound(req: Incoming):
        demo_only()
        if not re.fullmatch(r"\+120255501\d\d", req.phone):
            raise HTTPException(422, "Demo uses reserved fictional numbers +12025550100 through +12025550199")
        result = db.receive(req.sid, req.phone, req.body)
        return {"sid":req.sid,"result":result}

    @app.get("/api/dashboard")
    def dashboard():
        demo_only()
        result = db.snapshot()
        try:
            external = httpx.get(s.sandbox_url+"/state", timeout=2, trust_env=False)
            external.raise_for_status()
            result["provider"] = external.json()
            result["provider_online"] = True
        except httpx.HTTPError:
            result["provider"] = None
            result["provider_online"] = False
        result["database"] = "PostgreSQL" if db.pg else "SQLite"
        return result

    @app.get("/api/zip/{zip_code}")
    def zip_lookup(zip_code: str):
        """Explicit demo lookup; sends only a public ZIP to external service."""
        demo_only()
        if not re.fullmatch(r"[0-9]{5}", zip_code):
            raise HTTPException(422, "Enter a five-digit US ZIP")
        try:
            response = httpx.get(f"https://api.zippopotam.us/us/{zip_code}", timeout=5)
            if response.status_code == 404:
                raise HTTPException(404, "ZIP not found")
            response.raise_for_status()
            data = response.json()
            places = [{"city": p["place name"], "state": p["state abbreviation"]}
                      for p in data["places"]]
            return {"zip": zip_code, "places": places, "source": "Zippopotam.us"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(502, "ZIP lookup unavailable; check your internet connection") from exc

    @app.post("/api/fault")
    def fault(req: Fault):
        demo_only()
        try:
            response=httpx.post(s.sandbox_url+"/fault", json=req.model_dump(),timeout=3,trust_env=False)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(502,"Sandbox provider unavailable") from exc
        return response.json()

    @app.post("/api/reset")
    def reset():
        demo_only()
        with gate:
            try:
                response=httpx.post(s.sandbox_url+"/reset",timeout=3,trust_env=False)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise HTTPException(502,"Sandbox provider unavailable") from exc
            db.reset()
        return {"ok":True}

    if s.mode == "demo":
        app.mount("/static", StaticFiles(directory=STATIC), name="static")
        @app.get("/",response_class=HTMLResponse)
        def home():
            return (STATIC/"index.html").read_text(encoding="utf-8")

    return app
