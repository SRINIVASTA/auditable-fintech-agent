import io
import json
import os
import streamlit as st
from PIL import Image
from dotenv import load_dotenv
from google import genai
from google.genai import types

from agents.parser_agent import run_parser_with_guardrails
from agents.policy_agent import run_policy_evaluation
from agents.schemas import ScannedBillSchema
from agents.audit_logger import write_audit_record
from mcp_server.finance_tools import verify_bill_math

load_dotenv()

st.set_page_config(page_title="Auditable FinTech Agent", page_icon="🛡️", layout="wide")

st.title("🛡️ Auditable FinTech Agent — DevFest Vizag 2026")
st.caption("Multimodal Bill Scanning + Bounded Self-Correction + MCP Deterministic Math + HITL Circuit Breakers")

with open("data/sample_invoice.json", "r", encoding="utf-8") as f:
    samples = json.load(f)

# 5 Clear Sidebar Options
input_mode = st.sidebar.radio(
    "Choose Input Source",
    options=[
        "1. Preset Demo Scenarios (JSON)",
        "2. Live Interactive Form (Enter Numbers)",
        "3. Live Unstructured Text (Gemini Extraction)",
        "4. Live Camera Scan (Take Bill Photo)",
        "5. Upload Scanned File (PNG, JPG, TIF, PDF)"
    ]
)

max_auto_approve_limit = st.sidebar.number_input(
    "Bill Auto-Approval Policy Limit (₹ / $)", value=10000.0, step=1000.0
)


def process_and_audit_bill(bill_bytes: bytes, mime_type: str):
    """Shared pipeline for Option 4 (Camera) and Option 5 (Uploaded Scanned File)."""
    if not os.getenv("GEMINI_API_KEY"):
        st.error("GEMINI_API_KEY is missing in Streamlit Secrets.")
        return

    traces = []
    with st.spinner("Gemini Multimodal Vision extracting line items & totals..."):
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        prompt = (
            "You are a financial OCR parser. Extract all fields from this bill/receipt into JSON with keys: "
            "vendor_name (string), bill_number (string), bill_date (string), currency (string), "
            "line_items (list of objects with 'description' and 'amount' as float), "
            "subtotal (float), tax_amount (float), discount_amount (float), "
            "grand_total (float), extraction_confidence (float 0.0 to 1.0 based on scan clarity). "
            "IMPORTANT: On Indian GST retail receipts (like D-Mart), item amounts are already tax-inclusive "
            "and 'You Saved' is informational only—if line items already sum to grand_total, set tax_amount=0.0 "
            "and discount_amount=0.0 so they are not double-counted."
        )
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=bill_bytes, mime_type=mime_type),
                prompt
            ],
            config={"response_mime_type": "application/json"}
        )
        raw_extracted = json.loads(response.text)
        traces.append("[Gemini Vision Agent] Extracted structured JSON from scanned bill.")

    col1, col2 = st.columns([1, 1.3])
    with col1:
        st.markdown("#### 📄 Extracted Bill JSON")
        st.json(raw_extracted)

    with col2:
        st.markdown("#### 🔍 Deterministic Audit & Circuit Breaker Trace")
        try:
            bill = ScannedBillSchema(**raw_extracted)
            traces.append("[Pydantic Guardrail] Schema & currency symbol normalization PASSED.")

            # Deterministic MCP Math Verification
            items_sum = round(sum(item.amount for item in bill.line_items), 2) if bill.line_items else bill.subtotal
            math_check = verify_bill_math(
                line_items_sum=items_sum,
                tax_amount=bill.tax_amount,
                discount_amount=bill.discount_amount,
                reported_grand_total=bill.grand_total
            )
            traces.append(
                f"[MCP Tool: verify_bill_math] -> {math_check['status']} (Variance: {math_check['variance']})"
            )

            # Policy & Confidence Circuit Breakers
            reasons = []
            if not math_check["is_balanced"]:
                reasons.append(
                    f"BILL-RULE-01 Math Mismatch: Items ({items_sum}) + Tax ({bill.tax_amount}) - Discount ({bill.discount_amount}) "
                    f"= {math_check['expected_grand_total']}, but bill states {bill.grand_total} (Variance: {math_check['variance']})."
                )
            if bill.grand_total > max_auto_approve_limit:
                reasons.append(
                    f"BILL-RULE-02 Policy Limit Exceeded: Grand total {bill.grand_total} exceeds auto-approval cap of {max_auto_approve_limit}."
                )
            if bill.extraction_confidence < 0.85:
                reasons.append(
                    f"BILL-RULE-03 Low Scan Clarity: OCR confidence {bill.extraction_confidence:.2f} < 0.85."
                )

            if reasons:
                traces.append("[Circuit Breaker] TRIPPED -> Halting auto-approval. Routing to Human-in-the-Loop (HITL).")
                verdict = "HITL_ESCALATION"
                reason_text = " | ".join(reasons)
            else:
                traces.append("[Circuit Breaker] CLEAR -> Bill math, policy limit, and scan clarity verified.")
                verdict = "APPROVED"
                reason_text = None

            for step in traces:
                if "TRIPPED" in step or "FAIL" in step:
                    st.warning(step)
                else:
                    st.success(step)

            st.divider()
            if verdict == "APPROVED":
                st.success(f"### ✅ FINAL VERDICT: {verdict}")
            else:
                st.error(f"### 🛑 FINAL VERDICT: {verdict}")
                st.write(f"**Escalation Reason:** {reason_text}")

            audit_payload = {
                "vendor": bill.vendor_name,
                "bill_number": bill.bill_number,
                "verdict": verdict,
                "escalation_reason": reason_text,
                "deterministic_checks": math_check,
                "execution_trace": traces
            }
            with st.expander("📜 View Immutable Audit Log Record (JSON)"):
                st.json(audit_payload)

        except Exception as e:
            st.error(f"Schema Guardrail Rejected Bill: {e}")


# =====================================================================
# OPTION 4: LIVE CAMERA SCAN
# =====================================================================
if input_mode == "4. Live Camera Scan (Take Bill Photo)":
    st.subheader("📸 Option 4: Live Camera Bill Scanner")
    camera_photo = st.camera_input("Hold a receipt or bill in front of your camera and click Take Photo")
    if camera_photo and st.button("🚀 Scan & Audit Captured Photo", type="primary"):
        process_and_audit_bill(camera_photo.getvalue(), camera_photo.type)

# =====================================================================
# OPTION 5: UPLOAD SCANNED FILE (PNG, JPG, TIF, PDF)
# =====================================================================
elif input_mode == "5. Upload Scanned File (PNG, JPG, TIF, PDF)":
    st.subheader("📁 Option 5: Upload Scanned Bill / Invoice File")
    uploaded = st.file_uploader(
        "Choose a scanned file (PNG, JPG, JPEG, TIF, TIFF, WebP, or PDF)",
        type=["png", "jpg", "jpeg", "tif", "tiff", "webp", "pdf"]
    )
    if uploaded:
        raw_bytes = uploaded.getvalue()
        file_name = uploaded.name.lower()

        # Convert .tif/.tiff to PNG so both browser preview and Gemini Vision handle it seamlessly
        if file_name.endswith((".tif", ".tiff")):
            pil_img = Image.open(io.BytesIO(raw_bytes))
            buf = io.BytesIO()
            pil_img.convert("RGB").save(buf, format="PNG")
            display_bytes = buf.getvalue()
            send_mime = "image/png"
            st.image(display_bytes, caption=f"Converted TIFF Preview: {uploaded.name}", width=380)
        elif uploaded.type.startswith("image/"):
            display_bytes = raw_bytes
            send_mime = uploaded.type
            st.image(display_bytes, caption=f"Uploaded Scan: {uploaded.name}", width=380)
        else:
            display_bytes = raw_bytes
            send_mime = "application/pdf"
            st.info(f"PDF Document Ready: **{uploaded.name}**")

        if st.button("🚀 Audit Scanned File", type="primary"):
            process_and_audit_bill(display_bytes, send_mime)

# =====================================================================
# OPTIONS 1, 2, 3: FINANCIAL STATEMENT MODES
# =====================================================================
else:
    raw_doc = None
    if input_mode == "1. Preset Demo Scenarios (JSON)":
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

    elif input_mode == "2. Live Interactive Form (Enter Numbers)":
        st.sidebar.markdown("### Enter Live Financial Figures")
        entity = st.sidebar.text_input("Company Name", value="Vizag Tech Exports Pvt Ltd")
        assets_input = st.sidebar.text_input("Total Assets (try typing '$300,000')", value="300000")
        liabilities = st.sidebar.number_input("Total Liabilities ($)", value=180000.0, step=5000.0)
        equity = st.sidebar.number_input("Shareholders' Equity ($)", value=120000.0, step=5000.0)
        curr_assets = st.sidebar.number_input("Current Assets ($)", value=100000.0, step=5000.0)
        curr_liab = st.sidebar.number_input("Current Liabilities ($)", value=70000.0, step=5000.0)
        confidence = st.sidebar.slider("OCR Extraction Confidence", 0.50, 1.00, 0.95)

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

    elif input_mode == "3. Live Unstructured Text (Gemini Extraction)":
        sample_raw_text = (
            "Q4 2026 Financial Summary for Coromandel Logistics: "
            "Total Assets stand at $450,000. Total Liabilities are $280,000 "
            "and Shareholders Equity is $170,000. Current Assets are $140,000 "
            "against Current Liabilities of $100,000."
        )
        raw_text = st.sidebar.text_area("Paste Raw Financial Note / Email / OCR Text", value=sample_raw_text, height=180)
        if os.getenv("GEMINI_API_KEY"):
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
