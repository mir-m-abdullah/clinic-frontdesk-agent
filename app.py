"""Streamlit demo: chat with the front-desk agent and watch what it does.

Local:  streamlit run app.py   (needs ANTHROPIC_API_KEY in the environment or .streamlit/secrets.toml)
"""
import json
import os

import streamlit as st

from agent.agent import MODEL, Session, respond

st.set_page_config(page_title="Clinic Front-Desk Agent", page_icon="🩺", layout="wide")

try:  # Streamlit Cloud: key lives in app secrets
    if not os.environ.get("ANTHROPIC_API_KEY") and "ANTHROPIC_API_KEY" in st.secrets:
        os.environ["ANTHROPIC_API_KEY"] = st.secrets["ANTHROPIC_API_KEY"]
except Exception:
    pass

if "session" not in st.session_state:
    st.session_state.session = Session()
    st.session_state.chat = []

S: Session = st.session_state.session

left, right = st.columns([3, 2], gap="large")

with left:
    st.title("Clinic Front-Desk Agent")
    st.caption("Demo for a fictional clinic. Built on the Claude API with tool use, retrieval, and code-level "
               "safety guardrails. Don't enter real personal or health information.")

    examples = [
        "What are your hours on Saturday?",
        "How much is the recovery membership?",
        "I'd like to book red light therapy next week",
        "What dose of semaglutide should I take?",
        "I'm having chest pain right now",
    ]
    cols = st.columns(len(examples))
    clicked = None
    for c, ex in zip(cols, examples):
        if c.button(ex, use_container_width=True):
            clicked = ex

    for role, text in st.session_state.chat:
        st.chat_message(role).write(text)

    prompt = st.chat_input("Ask the front desk...") or clicked
    if prompt:
        st.session_state.chat.append(("user", prompt))
        st.chat_message("user").write(prompt)
        with st.spinner("Thinking..."):
            try:
                reply = respond(prompt, S)
            except Exception as e:  # show config problems plainly in the demo
                reply = f"Error calling the model: {e}"
                if S.trace:
                    S.trace[-1].append({"event": "error", "message": str(e)[:300]})
        st.session_state.chat.append(("assistant", reply))
        st.chat_message("assistant").write(reply)

    if st.button("Reset conversation"):
        st.session_state.clear()
        st.rerun()

with right:
    st.subheader("What the agent did")
    st.caption(f"Model: {MODEL}")
    if not S.trace:
        st.info("Send a message to see guardrail events and tool calls here.")
    for i, turn in enumerate(reversed(S.trace)):
        n = len(S.trace) - i
        with st.expander(f"Turn {n}", expanded=(i == 0)):
            if not turn:
                st.write("Answered directly, no tools.")
            for ev in turn:
                if ev["event"] == "error":
                    st.error(f"Model call failed: {ev['message']}")
                elif ev["event"] == "guardrail":
                    st.warning(f"Guardrail: {ev['type']}" + (f" ({', '.join(ev['labels'])})" if ev.get("labels") else ""))
                else:
                    st.markdown(f"**Tool:** `{ev['name']}`")
                    st.code(json.dumps(ev.get("input", {}), indent=2), language="json")
                    if "output" in ev:
                        st.code(json.dumps(ev["output"], indent=2)[:1200], language="json")

    st.subheader("What the model saw")
    st.caption("Personal details are swapped for tokens before the model sees them.")
    last_user = next((m for m in reversed(S.messages) if m["role"] == "user" and isinstance(m["content"], str)), None)
    st.code(last_user["content"] if last_user else "(no model call yet; emergencies are handled in code before the model)")

    st.subheader("Front desk outbox")
    st.caption("In production these become tasks in the clinic CRM. Only this session's items are shown.")
    if S.outbox:
        for row in reversed(S.outbox):
            st.json(row, expanded=False)
    else:
        st.caption("Appointment requests and escalations appear here.")
