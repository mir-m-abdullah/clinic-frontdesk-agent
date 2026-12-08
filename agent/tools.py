"""Tools the agent can call. The same functions back the MCP server (mcp_server.py).

In production, request_appointment and escalate_to_staff write to the clinic CRM
(GoHighLevel) as a task for the front desk. Here they append to a local JSONL
outbox so the demo runs with no outside accounts.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .guardrails import resolve_tokens
from .retrieval import get_index

OUTBOX = Path(__file__).resolve().parent.parent / "data" / "outbox.jsonl"

SERVICES = {
    "iv_therapy": 60, "longevity_consult": 60, "hormone_consult": 60, "weight_evaluation": 45,
    "red_light": 20, "compression": 30, "infrared_sauna": 30, "follow_up": 30,
}

# Opening hours by weekday (Mon=0). None = closed.
HOURS = {0: (9, 18), 1: (9, 18), 2: (9, 18), 3: (9, 18), 4: (9, 15), 5: (10, 14), 6: None}


def search_clinic_info(query: str) -> dict:
    hits = get_index().search(query, k=3)
    return {
        "results": [{"doc_id": c.doc_id, "title": c.title, "text": c.text, "score": round(s, 2)} for c, s in hits],
        "note": "Answer only from these results. If they don't cover the question, say so and offer to pass a message to staff.",
    }


def check_availability(service: str, preferred_date: str | None = None, today: dt.date | None = None) -> dict:
    """Return sample open slots. Deterministic so evals are repeatable.

    In production this calls the scheduling system (AdvancedMD) through its API.
    """
    if service not in SERVICES:
        return {"error": f"Unknown service '{service}'. Valid services: {sorted(SERVICES)}"}
    today = today or dt.date.today()
    start = today + dt.timedelta(days=1)
    if preferred_date:
        try:
            start = max(dt.date.fromisoformat(preferred_date), start)
        except ValueError:
            return {"error": "preferred_date must be YYYY-MM-DD"}
    slots = []
    day = start
    while len(slots) < 4 and (day - start).days < 14:
        hours = HOURS[day.weekday()]
        if hours:
            open_h, close_h = hours
            # Two sample slots per open day, varied by date so results look realistic.
            for h in (open_h + day.day % 3, close_h - 2):
                if open_h <= h < close_h and len(slots) < 4:
                    slots.append(f"{day.isoformat()} {h:02d}:00")
        day += dt.timedelta(days=1)
    return {"service": service, "duration_minutes": SERVICES[service], "open_slots": slots,
            "note": "Slots are held only after the front desk confirms the request."}


def _write(record: dict, sink: list | None = None) -> None:
    """Append to the session's sink if given (demo app), else to the JSONL outbox file."""
    if sink is not None:
        sink.append(record)
        return
    OUTBOX.parent.mkdir(parents=True, exist_ok=True)
    with OUTBOX.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def request_appointment(service: str, slot: str, patient_name: str, callback: str,
                        notes: str = "", vault: dict | None = None, sink: list | None = None) -> dict:
    if service not in SERVICES:
        return {"error": f"Unknown service '{service}'."}
    vault = vault or {}
    record = {
        "type": "appointment_request", "created": dt.datetime.now().isoformat(timespec="seconds"),
        "service": service, "slot": slot,
        # Tokens like [PHONE_1] are resolved here, server-side. The model never saw the real values.
        "patient_name": resolve_tokens(patient_name, vault), "callback": resolve_tokens(callback, vault),
        "notes": resolve_tokens(notes, vault),
    }
    _write(record, sink)
    return {"status": "submitted", "message": "Request sent to the front desk. They confirm within one business day."}


def escalate_to_staff(reason: str, summary: str, sink: list | None = None) -> dict:
    _write({"type": "escalation", "created": dt.datetime.now().isoformat(timespec="seconds"),
            "reason": reason, "summary": summary}, sink)
    return {"status": "escalated", "message": "A staff member will follow up."}


TOOL_SCHEMAS = [
    {
        "name": "search_clinic_info",
        "description": "Search the clinic's approved information: services, hours, location, prices, memberships, "
                       "insurance, policies, new patient steps. Use before answering any factual question about the clinic.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "check_availability",
        "description": "Get open appointment slots for a service.",
        "input_schema": {"type": "object", "properties": {
            "service": {"type": "string", "enum": sorted(SERVICES)},
            "preferred_date": {"type": "string", "description": "YYYY-MM-DD, optional"}},
            "required": ["service"]},
    },
    {
        "name": "request_appointment",
        "description": "Submit an appointment request for the front desk to confirm. Only call after the patient has "
                       "chosen a slot and given a name and a callback phone or email. Pass tokens like [PHONE_1] exactly as written.",
        "input_schema": {"type": "object", "properties": {
            "service": {"type": "string", "enum": sorted(SERVICES)},
            "slot": {"type": "string"}, "patient_name": {"type": "string"},
            "callback": {"type": "string"}, "notes": {"type": "string"}},
            "required": ["service", "slot", "patient_name", "callback"]},
    },
    {
        "name": "escalate_to_staff",
        "description": "Hand the conversation to a human: clinical questions, complaints, billing disputes, existing-patient "
                       "treatment questions, or anything the knowledge base doesn't cover.",
        "input_schema": {"type": "object", "properties": {
            "reason": {"type": "string", "enum": ["clinical_question", "billing", "complaint", "not_in_kb", "other"]},
            "summary": {"type": "string"}}, "required": ["reason", "summary"]},
    },
]
