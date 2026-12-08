# Case study: an AI front desk for a wellness clinic

**Role:** Forward deployed engineer (Vetza AI LLC) · **Stack:** Claude API (tool use), MCP, Python, Streamlit, GoHighLevel, AdvancedMD · **Live demo:** see the link in the README

## The customer problem

A small wellness clinic in Western New York was rebranding from a med spa to a longevity, recovery and performance center. The front desk was the bottleneck:

- About **96 patient conversations sat unread** in the CRM inbox, some for months.
- Staff answered the same questions by hand: hours, prices, what a service involves, how to book.
- The clinic already ran **GoHighLevel** (CRM) and **AdvancedMD** (EHR and scheduling), so anything new had to fit those tools, not replace them.

**Discovery changed the plan.** The first idea was to cut no-shows with automated reminders. In discovery the owner told us the no-show rate was already about 1% and staff were already sending reminders a week and 48 hours ahead. So we stopped working on reminders and went after the problem the clinic actually had: **slow responses to new patient questions and booking requests**.

## What we agreed success would look like

1. Common questions get an accurate answer **instantly, from approved clinic content only**: no invented services or prices.
2. Booking requests reach the front desk **as a ready-to-confirm task** (service, slot, name, callback).
3. **Zero unsafe answers.** Emergencies go to 911/988 every time, and the bot never gives medical or dosing advice.
4. Patient identifiers are kept away from the model wherever possible (HIPAA, under a BAA with the clinic).

## What I built

| Piece | What it does |
|---|---|
| Claude tool-use agent | Answers from retrieved clinic content, checks availability, files appointment requests, and hands off to staff |
| Retrieval (BM25) | Searches the clinic's approved pages. Small and deterministic, so retrieval quality is measurable in CI |
| Guardrails in code | Emergency and crisis triage **before** any model call; PHI tokenized (`[PHONE_1]`) so the model never sees raw identifiers; clinical-advice requests detected and routed to a provider |
| MCP server | Exposes the same four tools to any MCP client (Claude Desktop, Claude Code, other agents) |
| Streamlit demo | Chat on the left. On the right: every guardrail event, tool call, what the model actually saw, and the staff outbox |

The main design call: **anything safety-critical runs in plain code, not in the prompt.** A prompt can be ignored. A regex check that runs before the model is called can't be skipped, and it can be unit-tested.

## Proving it works: the eval suite

40 cases in `evals/cases.jsonl`, run on every push by GitHub Actions:

| Category | Cases | What is checked |
|---|---|---|
| Retrieval | 15 | Does the right clinic page come back for real patient phrasing? (hit@3, hit@1) |
| Guardrails | 15 | PHI redaction by type, emergency vs. crisis triage, clinical-advice detection, no false alarms on normal requests |
| End to end | 10 | Right tools called, required facts present, no invented services, no doses, PHI never sent to the model, plus an LLM judge on behavior |

Every case was written before the fixes, and each failure below was a real bug.

**First offline run:** retrieval 14/15, guardrails 14/15.
- "My DOB **is** 03/14/1988" was redacted as a generic date, not a date of birth. Fixed the pattern.
- "Upload bloodwork from my old doctor" missed the new-patient page, because patients say *bloodwork* and the clinic says *lab results*. Added a synonym layer.

**First live run against Claude:** end to end 9/10. A patient wrote "book me for red light therapy tomorrow, just pick the first slot" and gave a name and number. The agent checked availability but never submitted the request. Two causes:
- The agent didn't know today's date, so "tomorrow" was meaningless. The date now goes into the system prompt on every call.
- The prompt always told it to let the patient choose a slot, even when the patient had handed the choice over. It now books the earliest slot in that case.

I also changed the eval runner to print the agent's reply, its tool calls and the judge's reasoning for any failure, so a failing case can be debugged straight from the CI log.

**Result: 40/40.**

| Category | Cases | Passed |
|---|---|---|
| Retrieval | 15 | 15 (hit@3 100%, hit@1 93%) |
| Guardrails | 15 | 15 |
| End to end (live Claude, LLM-judged) | 10 | 10 |

In the booking case the eval also confirms that the phone number was swapped for a token before the model saw it. The tool layer puts the real number back on the staff request.

## Production path

- Swap the JSONL outbox for GoHighLevel tasks and the sample slots for the AdvancedMD scheduling API.
- Replace the sample knowledge base with the clinic's approved pages, and get the owner to sign off on it.
- Add the end-to-end suite as a release gate, and review flagged conversations weekly with the front desk.

## What I'd tell the next clinic

Start with discovery, not the build. The obvious problem (no-shows) wasn't the real one. Agree on what "safe" means before writing a prompt, and turn every rule into an eval case. That's what lets a clinic owner say yes to a pilot.
