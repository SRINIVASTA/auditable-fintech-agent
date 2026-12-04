import json
import os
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

input_mode = st.sidebar.radio(
    "Choose Input Source",
    options=[
        "Preset Demo Scenarios (JSON)",
        "Live Interactive Form (Enter Numbers)",
        "Live Unstructured Text (Gemini Extraction)"
    ]
)

raw_doc = None

if input_mode == "Preset Demo Scenarios (JSON)":
    scenario = st.sidebar.selectbox(
        "Select Scenario",
        options=[
            ("clean_pass", "1. Clean Pass (Balanced Statement)"),
            ("self_correcting_schema", "2. Self-Correcting Schema Error (OCR String)"),
            ("circuit_breaker_mismatch", "3. Circuit Breaker (Assets != Liabilities + Equity)")
        ],
        format_func=lambda x: x[1]
    )
    raw_doc = samples[scenario[0]]

elif input_mode == "Live Interactive Form (Enter Numbers)":
    st.sidebar.markdown("### Enter Live Financial Figures")
    entity = st.sidebar.text_input("Company Name", value="Vizag Tech Exports Pvt Ltd")
    assets_input = st.sidebar.text_input("Total Assets (try typing '$300,000')", value="300000")
    liabilities = st.sidebar.number_input("Total Liabilities ($)", value=180000.0, step=5000.0)
    equity = st.sidebar.number_input("Shareholders' Equity ($)", value=120000.0, step=5000.0)
    curr_assets = st.sidebar.number_input("Current Assets ($)", value=100000.0, step=5000.0)
    curr_liab = st.sidebar.number_input("Current Liabilities ($)", value=70000.0, step=5000.0)
    confidence = st.sidebar.slider("OCR Extraction Confidence", 0.50, 1.00, 0.95)

    # Keep assets as string if user typed symbols/commas to test self-correction!
    try:
        parsed_assets = float(assets_input)
    except ValueError:
        parsed_assets = assets_input

    raw_doc = {
        "document_id": "LIVE-2026-9001",
        "entity_name": entity,
        "reporting_period": "Q4 2026",
        "currency": "USD",
        "total_assets": parsed_assets,
        "total_liabilities": liabilities,
        "shareholders_equity": equity,
        "current_assets": curr_assets,
        "current_liabilities": curr_liab,
        "extraction_confidence": confidence
    }

elif input_mode == "Live Unstructured Text (Gemini Extraction)":
    sample_raw_text = (
        "Q4 2026 Financial Summary for Coromandel Logistics: "
        "Total Assets stand at $450,000. Total Liabilities are $280,000 "
        "and Shareholders Equity is $170,000. Current Assets are $140,000 "
        "against Current Liabilities of $100,000."
    )
    raw_text = st.sidebar.text_area("Paste Raw Financial Note / Email / OCR Text", value=sample_raw_text, height=180)
    
    if os.getenv("GEMINI_API_KEY"):
        from google import genai
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        prompt = (
            "Extract financial numbers into a pure JSON object with keys: "
            "document_id, entity_name, reporting_period, currency, total_assets, "
            "total_liabilities, shareholders_equity, current_assets, current_liabilities, extraction_confidence. "
            f"Text: {raw_text}"
        )
        try:
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config={"response_mime_type": "application/json"}
            )
            raw_doc = json.loads(resp.text)
        except Exception as e:
            st.error(f"Gemini extraction error: {e}")
    else:
        st.warning("Set GEMINI_API_KEY in Streamlit Secrets to parse custom raw text live.")

col1, col2 = st.columns([1, 1.3])

with col1:
    st.subheader("📄 Input Financial Payload")
    if raw_doc:
        st.json(raw_doc)
        run_btn = st.button("🚀 Run Auditable Pipeline", type="primary", use_container_width=True)
    else:
        run_btn = False

with col2:
    st.subheader("🔍 Agent Execution & Error Recovery Trace")
    if run_btn and raw_doc:
        all_traces = []
        validated_doc, parser_traces = run_parser_with_guardrails(raw_doc)
        all_traces.extend(parser_traces)

        decision, policy_traces = run_policy_evaluation(validated_doc)
        all_traces.extend(policy_traces)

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
