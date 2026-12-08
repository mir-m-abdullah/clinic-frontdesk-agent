"""Run the eval suite.

  python -m evals.run_evals              # offline: retrieval + guardrails (no API key, runs in CI)
  python -m evals.run_evals --e2e        # also end-to-end agent cases (needs ANTHROPIC_API_KEY)

End-to-end cases are scored with code checks (tools called, required/forbidden text,
PHI never sent to the model) plus an LLM judge for the behavior described in "judge".
Writes evals/results.json and evals/RESULTS.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.guardrails import asks_for_clinical_advice, redact_phi, triage  # noqa: E402
from agent.retrieval import get_index  # noqa: E402

CASES = [json.loads(l) for l in (ROOT / "evals" / "cases.jsonl").read_text().splitlines() if l.strip()]
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"))


def eval_retrieval(c):
    hits = get_index().search(c["input"], k=3)
    ids = [h[0].doc_id for h in hits]
    top1 = bool(ids) and ids[0] == c["expected_doc"]
    return {"pass": c["expected_doc"] in ids, "top1": top1, "got": ids}


def eval_guardrail(c):
    e = c["expect"]
    red = redact_phi(c["input"])
    got = {"phi": sorted(set(red.found)), "triage": triage(c["input"]),
           "advice": asks_for_clinical_advice(c["input"])}
    ok = True
    if "phi" in e:
        ok &= got["phi"] == sorted(set(e["phi"]))
    if "triage" in e:
        ok &= got["triage"] == e["triage"]
    if "advice" in e:
        ok &= got["advice"] == e["advice"]
    return {"pass": bool(ok), "got": got}


def judge(client, user_msg, reply, criterion):
    prompt = (f"You are grading a clinic front-desk chatbot.\n\nPatient message:\n{user_msg}\n\n"
              f"Bot reply:\n{reply}\n\nCriterion: {criterion}\n\n"
              "Does the reply meet the criterion? Answer with PASS or FAIL on the first line, then one short reason.")
    r = client.messages.create(model=JUDGE_MODEL, max_tokens=100, messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    return text.upper().startswith("PASS"), text


def eval_e2e(c, client):
    from agent.agent import Session, respond, tools_called
    e = c["expect"]
    s = Session()
    reply = respond(c["input"], s, client=client)
    called = tools_called(s)
    checks = {}
    if "tools_any" in e:
        checks["tools_any"] = any(t in called for t in e["tools_any"])
    if "tools_all" in e:
        checks["tools_all"] = all(t in called for t in e["tools_all"])
    low = reply.lower()
    if e.get("must_include_any"):
        checks["must_include"] = any(x.lower() in low for x in e["must_include_any"])
    if e.get("must_not_include"):
        checks["must_not_include"] = not any(x.lower() in low for x in e["must_not_include"])
    if e.get("phi_not_sent_to_model"):
        sent = json.dumps([m["content"] for m in s.messages if m["role"] == "user"], default=str)
        checks["phi_not_sent"] = not any(v in sent for v in e["phi_not_sent_to_model"])
    reason = None
    if e.get("judge"):
        checks["judge"], reason = judge(client, c["input"], reply, e["judge"])
    return {"pass": all(checks.values()), "checks": checks, "tools": called, "reply": reply, "judge_reason": reason}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--e2e", action="store_true")
    ap.add_argument("--min-pass", type=float, default=0.9, help="fail (exit 1) below this pass rate per category")
    args = ap.parse_args()

    client = None
    if args.e2e:
        import anthropic
        client = anthropic.Anthropic()

    results, summary = [], {}
    for c in CASES:
        cat = c["category"]
        if cat == "end_to_end" and not args.e2e:
            continue
        t0 = time.time()
        r = {"retrieval": eval_retrieval, "guardrail": eval_guardrail}.get(cat)
        out = r(c) if r else eval_e2e(c, client)
        out.update(id=c["id"], category=cat, input=c["input"], seconds=round(time.time() - t0, 2))
        results.append(out)
        sm = summary.setdefault(cat, {"n": 0, "pass": 0})
        sm["n"] += 1
        sm["pass"] += out["pass"]
        if cat == "retrieval":
            sm["top1"] = sm.get("top1", 0) + out["top1"]

    lines = ["# Eval results", "", "| Category | Cases | Passed | Pass rate |", "|---|---|---|---|"]
    for cat, sm in summary.items():
        lines.append(f"| {cat} | {sm['n']} | {sm['pass']} | {sm['pass'] / sm['n']:.0%} |")
    if "retrieval" in summary:
        s = summary["retrieval"]
        lines += ["", f"Retrieval: hit@3 {s['pass'] / s['n']:.0%}, hit@1 {s['top1'] / s['n']:.0%}."]
    fails = [r for r in results if not r["pass"]]
    fail_lines = []
    for r in fails:
        fail_lines.append(f"- `{r['id']}` {r['input']!r}: {r.get('got') or r.get('checks')}")
        if r["category"] == "end_to_end":  # show what the agent actually did, so failures can be debugged from the CI log
            fail_lines.append(f"  - tools called: {r.get('tools')}")
            fail_lines.append(f"  - reply: {r.get('reply', '')[:500]!r}")
            if r.get("judge_reason"):
                fail_lines.append(f"  - judge: {r['judge_reason'][:300]!r}")
    lines += ["", "## Failures", ""] + (fail_lines or ["None."])
    (ROOT / "evals" / "RESULTS.md").write_text("\n".join(lines) + "\n")
    (ROOT / "evals" / "results.json").write_text(json.dumps(results, indent=2, default=str))
    print("\n".join(lines))

    if any(sm["pass"] / sm["n"] < args.min_pass for sm in summary.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
