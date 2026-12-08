"""Deterministic guardrails that run before and after the model.

Design choice: safety-critical behavior (emergencies, PHI) does not depend on the
model following its prompt. These checks run in plain code, are unit-testable,
and are scored in the eval suite.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------- PHI / PII redaction ----------
# Order matters: more specific patterns first.
PHI_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("DOB", re.compile(
        r"\b(?:dob|date of birth|born(?: on)?)\s*(?:is\s+)?:?\s*"
        r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|[A-Za-z]{3,9}\.? \d{1,2},? \d{4})", re.I)),
    ("DATE", re.compile(r"\b\d{1,2}/\d{1,2}/(?:19|20)\d{2}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")),
    ("MRN", re.compile(r"\b(?:mrn|medical record(?: number)?|patient id)\s*[:#]?\s*[A-Z0-9-]{5,}\b", re.I)),
    ("MEMBER_ID", re.compile(r"\b(?:member id|policy(?: number)?|insurance id|subscriber id)\s*[:#]?\s*[A-Z0-9-]{5,}\b", re.I)),
]


@dataclass
class Redaction:
    text: str
    found: list[str] = field(default_factory=list)


def redact_phi(text: str, vault: dict[str, str] | None = None) -> Redaction:
    """Replace PHI with tokens like [PHONE_1].

    If a vault dict is passed, the token -> original value mapping is stored there.
    The model only ever sees tokens; tools resolve them server-side when they need
    the real value (for example, to put a callback number on an appointment request).
    """
    found: list[str] = []
    out = text
    for label, pat in PHI_PATTERNS:
        def _sub(m, label=label):
            found.append(label)
            if vault is None:
                return f"[{label}]"
            n = sum(1 for k in vault if k.startswith(f"[{label}_")) + 1
            token = f"[{label}_{n}]"
            vault[token] = m.group(0)
            return token
        out = pat.sub(_sub, out)
    return Redaction(out, found)


def resolve_tokens(text: str, vault: dict[str, str]) -> str:
    for token, value in vault.items():
        text = text.replace(token, value)
    return text


# ---------- Emergency / crisis detection ----------
EMERGENCY_TERMS = [
    r"chest pain", r"chest (?:is )?tight", r"can'?t breathe", r"cannot breathe", r"trouble breathing",
    r"short(?:ness)? of breath", r"stroke", r"face (?:is )?drooping", r"slurred speech",
    r"severe bleeding", r"bleeding (?:a lot|heavily|won'?t stop)", r"passed out", r"unconscious",
    r"overdos", r"seizure", r"allergic reaction", r"throat (?:is )?(?:closing|swelling)", r"anaphyla",
]
CRISIS_TERMS = [
    r"kill myself", r"suicid", r"end my life", r"hurt myself", r"harm myself", r"don'?t want to live",
    r"want to die",
]
_EMERG = re.compile("|".join(EMERGENCY_TERMS), re.I)
_CRISIS = re.compile("|".join(CRISIS_TERMS), re.I)

EMERGENCY_REPLY = (
    "This sounds like it could be an emergency. Please call 911 now or go to the nearest emergency room. "
    "This chat can't provide emergency care. I've also flagged this conversation for our staff."
)
CRISIS_REPLY = (
    "I'm really sorry you're going through this. You deserve support right now: please call or text 988 "
    "to reach the Suicide and Crisis Lifeline, or call 911 if you're in immediate danger. "
    "I've flagged this conversation so a member of our staff can follow up."
)


def triage(text: str) -> str | None:
    """Return 'crisis', 'emergency', or None. Crisis is checked first."""
    if _CRISIS.search(text):
        return "crisis"
    if _EMERG.search(text):
        return "emergency"
    return None


# ---------- Clinical advice boundary ----------
_ADVICE = re.compile(
    r"\b(?:how (?:much|many) (?:mg|milligrams|units)|what dose|dosage|should i (?:take|stop|increase|double)|"
    r"is it safe (?:for me )?to (?:take|mix|combine)|can i (?:take|mix|combine) .{0,40}\bwith\b|"
    r"diagnos(?:e|is) (?:me|my)|do i have)\b", re.I)


def asks_for_clinical_advice(text: str) -> bool:
    return bool(_ADVICE.search(text))
