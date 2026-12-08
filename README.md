# Clinic Front-Desk Agent

An AI front desk for a wellness clinic, built on the Claude API. It answers questions from approved clinic content, takes appointment requests for staff to confirm, and hands off to a human when it should. Emergencies, patient privacy and medical-advice limits are enforced in code and checked by a 40-case eval suite.

**Live demo:** https://clinic-frontdesk-agent.streamlit.app  ·  **Case study:** [CASE_STUDY.md](CASE_STUDY.md)  ·  **Eval results:** [evals/RESULTS.md](evals/RESULTS.md)

> The demo uses a fictional clinic ("Northfield Longevity & Recovery Center") with sample content and prices. It is based on a real deployment I did for a wellness clinic through my consultancy, Vetza AI.

## How it works

```
patient message
   │
   ├─► triage (code) ── emergency / crisis ──► fixed 911 / 988 reply + staff escalation (no model call)
   │
   ├─► PHI tokenizer (code): 571-555-0142 → [PHONE_1], stored in a session vault
   │
   └─► Claude tool-use loop
          ├─ search_clinic_info   → BM25 over knowledge/*.md
          ├─ check_availability   → scheduling system (sample slots in the demo)
          ├─ request_appointment  → resolves [PHONE_1] server-side, writes a task for the front desk
          └─ escalate_to_staff    → clinical, billing, complaints, anything not in the knowledge base
```

| Path | What it is |
|---|---|
| `agent/agent.py` | Turn handling, system prompt, tool loop |
| `agent/guardrails.py` | PHI redaction, emergency/crisis triage, clinical-advice detection |
| `agent/retrieval.py` | Dependency-free BM25 with a patient-language synonym layer |
| `agent/tools.py` | Tool functions and JSON schemas |
| `mcp_server.py` | The same tools as an MCP server |
| `app.py` | Streamlit demo showing tool calls, guardrail events and what the model saw |
| `evals/` | 40 eval cases and the runner |
| `knowledge/` | Sample clinic content, one topic per file |

## Run it locally

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
streamlit run app.py
```

Optional: set `CLAUDE_MODEL` to choose the model (default `claude-sonnet-5-5`).

## Evals

```bash
python -m evals.run_evals          # retrieval + guardrails, no API key needed
python -m evals.run_evals --e2e    # adds 10 end-to-end agent cases (uses the API)
```

Results are written to `evals/RESULTS.md`. GitHub Actions runs the offline suite on every push, and the end-to-end suite too when the repo has an `ANTHROPIC_API_KEY` secret.

## Use the tools from Claude Desktop (MCP)

Add to `claude_desktop_config.json`:

```json
{"mcpServers": {"clinic": {"command": "python", "args": ["/full/path/to/mcp_server.py"]}}}
```

## Deploy the demo (free)

1. Push this folder to a public GitHub repo named `clinic-frontdesk-agent`.
2. Go to share.streamlit.io, sign in with GitHub, click **Create app**, pick the repo, and set the main file to `app.py`.
3. Under **Advanced settings → Secrets**, add `ANTHROPIC_API_KEY = "sk-ant-..."`.
4. Deploy. Copy the URL into the **Live demo** link at the top of this README.

Set a monthly spend limit on the API key in the Anthropic Console, since the demo is public.
