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
            "Extract tax_amount and discount_amount exactly as printed if shown."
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
# OPTION 5: BATCH & SINGLE SCANNED FILE AUDIT (PNG, JPG, TIF, PDF, ZIP)
# =====================================================================
elif input_mode == "5. Upload Scanned File (PNG, JPG, TIF, PDF)":
    import zipfile
    from pathlib import Path
    from concurrent.futures import ThreadPoolExecutor, as_completed

    st.subheader("📚 Option 5: Batch & Single Bill Auditing (PNG, JPG, TIF, PDF, ZIP)")

    batch_source = st.radio(
        "Batch Source",
        ["⚡ Built-in Repo Batch (devfest_10_sample_bills.zip)", "📤 Upload Custom Files / .ZIP Archive"],
        horizontal=True
    )

    max_workers = st.slider("Parallel Workers", min_value=1, max_value=10, value=5, help="Higher = faster batch speed")
    queued_items = []  # List of (filename, raw_bytes, mime_type)
    valid_exts = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".pdf")

    def _normalize_bytes(raw_b: bytes, fname: str):
        low = fname.lower()
        if low.endswith((".tif", ".tiff")):
            pil_img = Image.open(io.BytesIO(raw_b))
            buf = io.BytesIO()
            pil_img.convert("RGB").save(buf, format="PNG")
            return buf.getvalue(), "image/png"
        elif low.endswith(".pdf"):
            return raw_b, "application/pdf"
        else:
            ext = low.split(".")[-1]
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            return raw_b, mime

    def _extract_zip_bytes(zip_bytes: bytes):
        items = []
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            for inner_name in sorted(zf.namelist()):
                if inner_name.startswith("__MACOSX") or inner_name.endswith("/"):
                    continue
                if inner_name.lower().endswith(valid_exts):
                    short_name = Path(inner_name).name
                    clean_b, mime_t = _normalize_bytes(zf.read(inner_name), short_name)
                    items.append((short_name, clean_b, mime_t))
        return items

    if batch_source == "⚡ Built-in Repo Batch (devfest_10_sample_bills.zip)":
        repo_zip_candidates = [Path("data/devfest_10_sample_bills.zip"), Path("devfest_10_sample_bills.zip")]
        found_zip = next((p for p in repo_zip_candidates if p.exists()), None)
        if found_zip:
            queued_items = _extract_zip_bytes(found_zip.read_bytes())
            st.success(f"📂 Loaded `{found_zip}` directly from GitHub repo (**{len(queued_items)} bills** ready).")
        else:
            st.warning("Upload `devfest_10_sample_bills.zip` into your GitHub `data/` folder first, or switch to Custom Upload.")
    else:
        uploaded_files = st.file_uploader(
            "Select 1 or more scanned bills (PNG, JPG, JPEG, TIF, TIFF, WebP, PDF) or a .ZIP archive",
            type=["png", "jpg", "jpeg", "tif", "tiff", "webp", "pdf", "zip"],
            accept_multiple_files=True
        )
        if uploaded_files:
            for up_file in uploaded_files:
                fname_lower = up_file.name.lower()
                if fname_lower.endswith(".zip"):
                    queued_items.extend(_extract_zip_bytes(up_file.getvalue()))
                elif fname_lower.endswith(valid_exts):
                    clean_b, mime_t = _normalize_bytes(up_file.getvalue(), up_file.name)
                    queued_items.append((up_file.name, clean_b, mime_t))

    if queued_items:
        if st.button(f"🚀 Process Batch of {len(queued_items)} Bill(s) Now", type="primary"):
            if not os.getenv("GEMINI_API_KEY"):
                st.error("GEMINI_API_KEY is missing in Streamlit Secrets.")
            else:
                progress_bar = st.progress(0)
                status_box = st.empty()
                batch_results = []

                def _worker(item):
                    fname, b_data, m_type = item
                    try:
                        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
                        prompt = (
                            "You are a financial OCR parser. Extract all fields from this bill/receipt into JSON with keys: "
                            "vendor_name (string), bill_number (string), bill_date (string), currency (string), "
                            "line_items (list of objects with 'description' and 'amount' as float), "
                            "subtotal (float), tax_amount (float), discount_amount (float), "
                            "grand_total (float), extraction_confidence (float 0.0 to 1.0 based on scan clarity). "
                            "Extract tax_amount and discount_amount exactly as printed if shown."
                        )
                        resp = client.models.generate_content(
                            model="gemini-2.5-flash",
                            contents=[types.Part.from_bytes(data=b_data, mime_type=m_type), prompt],
                            config={"response_mime_type": "application/json"}
                        )
                        raw_ext = json.loads(resp.text)
                        bill = ScannedBillSchema(**raw_ext)
                        items_sum = round(sum(i.amount for i in bill.line_items), 2) if bill.line_items else bill.subtotal
                        math_chk = verify_bill_math(
                            line_items_sum=items_sum,
                            tax_amount=bill.tax_amount,
                            discount_amount=bill.discount_amount,
                            reported_grand_total=bill.grand_total
                        )
                        reasons = []
                        if not math_chk["is_balanced"]:
                            reasons.append(
                                f"BILL-RULE-01 Math Mismatch: Expected {math_chk['expected_grand_total']} "
                                f"({math_chk['detected_tax_structure']}), got {bill.grand_total} (Variance: {math_chk['variance']})."
                            )
                        if bill.grand_total > max_auto_approve_limit:
                            reasons.append(f"BILL-RULE-02 Policy Limit Exceeded: {bill.grand_total} > {max_auto_approve_limit}.")
                        if bill.extraction_confidence < 0.85:
                            reasons.append(f"BILL-RULE-03 Low Scan Clarity: OCR confidence {bill.extraction_confidence:.2f} < 0.85.")

                        verdict = "HITL_ESCALATION" if reasons else "APPROVED"
                        reason_str = " | ".join(reasons) if reasons else None
                        return (fname, {
                            "vendor": bill.vendor_name,
                            "bill_number": bill.bill_number,
                            "currency": bill.currency,
                            "reported_total": bill.grand_total,
                            "expected_total": math_chk["expected_grand_total"],
                            "variance": math_chk["variance"],
                            "structure": math_chk["detected_tax_structure"],
                            "verdict": verdict,
                            "escalation_reason": reason_str,
                            "raw_extracted": raw_ext
                        }, None)
                    except Exception as exc:
                        return (fname, None, str(exc))

                completed = 0
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = [executor.submit(_worker, item) for item in queued_items]
                    for future in as_completed(futures):
                        batch_results.append(future.result())
                        completed += 1
                        progress_bar.progress(completed / len(queued_items))
                        status_box.markdown(f"⚡ Audited **{completed} / {len(queued_items)}** bills...")

                status_box.success(f"✅ Batch complete! Processed **{len(queued_items)}** bills in parallel.")

                approved_cnt = sum(1 for _, r, e in batch_results if r and r["verdict"] == "APPROVED")
                hitl_cnt = sum(1 for _, r, e in batch_results if r and r["verdict"] == "HITL_ESCALATION")
                err_cnt = sum(1 for _, r, e in batch_results if e is not None)
                total_spend = sum(r["reported_total"] for _, r, e in batch_results if r)

                m1, m2, m3, m4, m5 = st.columns(5)
                m1.metric("Batch Size", len(queued_items))
                m2.metric("Total Billed", f"{total_spend:,.2f}")
                m3.metric("Auto-Approved ✅", approved_cnt)
                m4.metric("HITL Escalated 🛑", hitl_cnt)
                m5.metric("Schema Errors ⚠️", err_cnt)

                summary_rows = [
                    {
                        "file": f,
                        "vendor": r["vendor"] if r else "ERROR",
                        "bill_no": r["bill_number"] if r else "-",
                        "total": r["reported_total"] if r else 0.0,
                        "expected": r["expected_total"] if r else 0.0,
                        "variance": r["variance"] if r else 0.0,
                        "tax_structure": r["structure"] if r else "-",
                        "verdict": r["verdict"] if r else "SCHEMA_ERROR",
                        "reason": r["escalation_reason"] if r else e
                    }
                    for f, r, e in sorted(batch_results, key=lambda x: x[0])
                ]
                st.dataframe(summary_rows, use_container_width=True)

                st.download_button(
                    label="⬇️ Download Full Batch Audit Report (JSON)",
                    data=json.dumps(summary_rows, indent=2),
                    file_name="devfest_batch_audit_report.json",
                    mime="application/json"
                )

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
