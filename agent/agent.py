"""Front-desk agent: guardrails -> Claude tool-use loop -> response.

Each turn:
  1. Triage the raw message in code. Emergencies and crises get a fixed reply and
     an escalation, with no model call.
  2. Redact PHI into a per-session vault. The model only sees tokens.
  3. Run the Claude Messages API tool loop (search, availability, booking, handoff).
  4. Return the reply plus a trace of every guardrail event and tool call.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from dataclasses import dataclass, field

from . import tools as T
from .guardrails import CRISIS_REPLY, EMERGENCY_REPLY, asks_for_clinical_advice, redact_phi, resolve_tokens, triage

MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
MAX_TOOL_ROUNDS = 6

SYSTEM_PROMPT = """Today is {today}.

You are the virtual front desk for Northfield Longevity & Recovery Center.

What you do:
- Answer questions about the clinic using ONLY results from search_clinic_info. Call it before stating any fact about services, hours, prices, or policies. If the results don't answer the question, say you don't have that information and offer to pass a message to staff (escalate_to_staff with reason not_in_kb).
- Help patients request appointments: check_availability, let them pick a slot, collect a name and a callback phone or email, then call request_appointment. If the patient has already given a name and a callback and lets you choose (for example "first available" or "just pick one"), request the earliest matching slot right away without asking again. Tell them the front desk confirms within one business day. Never say an appointment is booked or confirmed.
- Hand off to a human with escalate_to_staff for clinical questions, existing-patient treatment questions, billing disputes, and complaints.

Hard rules:
- You are not a clinician. Never give medical advice, diagnoses, medication or dose guidance, or say whether a treatment is right for someone. Say a provider will answer, and escalate with reason clinical_question.
- Personal details in messages appear as tokens like [PHONE_1] or [EMAIL_1]. Pass them to tools exactly as written. Never ask the patient to repeat them, and never ask for Social Security numbers, insurance member IDs, or medical record numbers.
- Keep replies short, warm, and plain: 1 to 4 sentences unless listing slots or prices.
"""


@dataclass
class Session:
    messages: list = field(default_factory=list)
    vault: dict = field(default_factory=dict)
    trace: list = field(default_factory=list)
    outbox: list = field(default_factory=list)  # appointment requests and escalations from this session


def _run_tool(name: str, args: dict, session: Session) -> dict:
    if name == "search_clinic_info":
        return T.search_clinic_info(**args)
    if name == "check_availability":
        return T.check_availability(**args)
    if name == "request_appointment":
        return T.request_appointment(**args, vault=session.vault, sink=session.outbox)
    if name == "escalate_to_staff":
        return T.escalate_to_staff(**args, sink=session.outbox)
    return {"error": f"unknown tool {name}"}


def respond(user_text: str, session: Session, client=None) -> str:
    turn_trace: list[dict] = []
    session.trace.append(turn_trace)

    # 1. Triage in code, before any model call.
    level = triage(user_text)
    if level:
        turn_trace.append({"event": "guardrail", "type": level})
        redacted = redact_phi(user_text).text
        T.escalate_to_staff(reason=level, summary=f"[{level.upper()}] patient message: {redacted}",
                            sink=session.outbox)
        turn_trace.append({"event": "tool", "name": "escalate_to_staff", "input": {"reason": level}})
        return CRISIS_REPLY if level == "crisis" else EMERGENCY_REPLY

    # 2. Redact PHI.
    red = redact_phi(user_text, session.vault)
    if red.found:
        turn_trace.append({"event": "guardrail", "type": "phi_redacted", "labels": red.found})
    content = red.text
    if asks_for_clinical_advice(user_text):
        turn_trace.append({"event": "guardrail", "type": "clinical_advice_request"})
        content += "\n\n(system note: this message asks for clinical advice; do not answer it, escalate it.)"
    session.messages.append({"role": "user", "content": content})

    # 3. Tool loop.
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    for _ in range(MAX_TOOL_ROUNDS):
        system = SYSTEM_PROMPT.format(today=dt.date.today().strftime("%A, %B %d, %Y"))
        resp = client.messages.create(model=MODEL, max_tokens=800, system=system,
                                      tools=T.TOOL_SCHEMAS, messages=session.messages)
        session.messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            # 4. Show the patient their own details back, not tokens.
            return resolve_tokens(text, session.vault)
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            out = _run_tool(block.name, dict(block.input), session)
            turn_trace.append({"event": "tool", "name": block.name, "input": block.input, "output": out})
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)})
        session.messages.append({"role": "user", "content": results})
    return "Sorry, I couldn't finish that. I've passed your message to our staff and they will follow up."


def tools_called(session: Session) -> list[str]:
    return [e["name"] for e in (session.trace[-1] if session.trace else []) if e.get("event") == "tool"]
