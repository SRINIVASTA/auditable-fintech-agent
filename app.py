import json
import streamlit as st
from dotenv import load_dotenv
from agents.parser_agent import run_parser_with_guardrails
from agents.policy_agent import run_policy_evaluation
from agents.audit_logger import write_audit_record

load_dotenv()

st.set_page_config(page_title="Auditable FinTech Agent", page_icon="🛡️", layout="wide")

st.title("🛡️ Auditable FinTech Agent — DevFest Vizag 2026")
st.caption("Demonstrating Bounded Self-Correction, MCP Deterministic Tools, and HITL Circuit Breakers")

with open("data/sample_invoice.json", "r", encoding="utf-8") as f:
    samples = json.load(f)

scenario = st.sidebar.selectbox(
    "Select Live Demo Scenario",
    options=[
        ("clean_pass", "1. Clean Pass (Balanced Statement)"),
        ("self_correcting_schema", "2. Self-Correcting Schema Error (OCR Dirty String)"),
        ("circuit_breaker_mismatch", "3. Circuit Breaker (Assets != Liabilities + Equity)")
    ],
    format_func=lambda x: x[1]
)

selected_key = scenario[0]
raw_doc = samples[selected_key]

col1, col2 = st.columns([1, 1.3])

with col1:
    st.subheader("📄 Input Financial Payload")
    st.json(raw_doc)
    run_btn = st.button("🚀 Run Auditable Pipeline", type="primary", use_container_width=True)

with col2:
    st.subheader("🔍 Agent Execution & Error Recovery Trace")
    if run_btn:
        all_traces = []
        # Step 1: Parser + Pydantic Guardrails
        validated_doc, parser_traces = run_parser_with_guardrails(raw_doc)
        all_traces.extend(parser_traces)

        # Step 2: Policy + MCP Tools + Circuit Breaker
        decision, policy_traces = run_policy_evaluation(validated_doc)
        all_traces.extend(policy_traces)

        # Step 3: Immutable Audit Trail
        audit_record = write_audit_record(validated_doc, decision, all_traces)

        for step in all_traces:
            if "CAUGHT ERROR" in step or "TRIPPED" in step:
                st.warning(step)
            elif "self-correction" in step:
                st.info(step)
            else:
                st.success(step)

        st.divider()
        if decision.verdict == "APPROVED":
            st.success(f"### ✅ FINAL VERDICT: {decision.verdict}")
        else:
            st.error(f"### 🛑 FINAL VERDICT: {decision.verdict}")
            st.write(f"**Escalation Reason:** {decision.escalation_reason}")

        with st.expander("📜 View Immutable Audit Log Record (JSON)"):
            st.json(audit_record)
