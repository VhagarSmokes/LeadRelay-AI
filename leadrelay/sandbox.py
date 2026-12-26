"""Provider service for LeadRelay AI.

Supports real Gemini AI responses and simulated SMS/CRM APIs.
Uses fictional contacts only.
"""

import os
import re

from threading import Lock
from uuid import uuid4
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="LeadRelay Provider Service")

lock = Lock()

state = {
    "sms": [],
    "crm": {},
    "ai_calls": 0,
    "fail_ai": 0,
    "ambiguous_sms": False
}


# -----------------------------
# REQUEST MODELS
# -----------------------------

class AIRequest(BaseModel):
    message: str
    history: list[dict] = Field(default_factory=list)


class SMSRequest(BaseModel):
    message_id: str
    to: str
    body: str


class Fault(BaseModel):
    fail_ai: int = Field(default=0, ge=0, le=3)
    ambiguous_sms: bool = False


# -----------------------------
# HEALTH CHECK
# -----------------------------

@app.get("/health")
def health():
    return {
        "status": "ok",
        "ai_provider": os.getenv("AI_PROVIDER", "demo"),
        "sms_provider": "sandbox",
        "crm_provider": "sandbox"
    }


# -----------------------------
# AI RESPONSE GENERATION
# -----------------------------

@app.post("/ai/complete")
def complete(req: AIRequest):

    with lock:
        state["ai_calls"] += 1

        if state["fail_ai"] > 0:
            state["fail_ai"] -= 1

            raise HTTPException(
                status_code=503,
                detail="Injected temporary AI provider failure"
            )

    # Real Gemini API

    if os.getenv("AI_PROVIDER", "demo") == "gemini":

        from .ai_agent import generate_gemini_reply

        try:
            return generate_gemini_reply(
                req.message,
                req.history
            )

        except Exception as exc:

            print(
                "Gemini API error:",
                type(exc).__name__,
                flush=True
            )

            raise HTTPException(
                status_code=502,
                detail="Gemini API request failed"
            ) from exc

    # Deterministic sandbox mode

    combined = " ".join(
        [t["body"] for t in req.history] + [req.message]
    ).lower()

    insurance = next(
        (
            x for x in (
                "auto",
                "home",
                "life",
                "renters",
                "business"
            )
            if re.search(r"\b" + x + r"\b", combined)
        ),
        None
    )

    zip_code = re.search(r"\b\d{5}\b", combined)

    if not insurance:
        return {
            "reply": (
                "Happy to help! What type of insurance "
                "are you looking for?"
            ),
            "qualified": False
        }

    if not zip_code:
        return {
            "reply": (
                f"Thanks! What is your 5-digit ZIP code "
                f"so an agent can follow up about "
                f"{insurance} insurance?"
            ),
            "qualified": False
        }

    return {
        "reply": (
            "Thanks for sharing those details. An insurance "
            "agent can follow up to discuss your options."
        ),
        "qualified": True
    }


# -----------------------------
# SIMULATED SMS PROVIDER
# -----------------------------

@app.post("/sms/send")
def send(req: SMSRequest):

    with lock:

        sid = "SM" + uuid4().hex

        state["sms"].append({
            "sid": sid,
            **req.model_dump()
        })

        # Simulate successful acceptance followed
        # by an ambiguous provider error.

        if state["ambiguous_sms"]:

            state["ambiguous_sms"] = False

            raise HTTPException(
                status_code=502,
                detail="Injected error after accepting SMS"
            )

    return {
        "sid": sid,
        "status": "accepted"
    }


# -----------------------------
# SIMULATED CRM PROVIDER
# -----------------------------

@app.post("/crm/leads")
def crm(payload: dict):

    with lock:
        state["crm"][payload["phone"]] = payload

    return {
        "status": "accepted"
    }


# -----------------------------
# FAILURE INJECTION
# -----------------------------

@app.post("/fault")
def fault(req: Fault):

    with lock:

        state["fail_ai"] = req.fail_ai

        state["ambiguous_sms"] = req.ambiguous_sms

    return {
        "ok": True
    }


# -----------------------------
# PROVIDER STATISTICS
# -----------------------------

@app.get("/state")
def get_state():

    with lock:

        return {
            "sms": list(state["sms"]),
            "crm": list(state["crm"].values()),
            "ai_calls": state["ai_calls"],
            "ai_provider": os.getenv("AI_PROVIDER", "demo")
        }


# -----------------------------
# RESET DEMO
# -----------------------------

@app.post("/reset")
def reset():

    with lock:

        state.update(
            sms=[],
            crm={},
            ai_calls=0,
            fail_ai=0,
            ambiguous_sms=False
        )

    return {
        "ok": True
    }