import csv
import io
import json
import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional, Tuple

import streamlit as st
from PIL import Image
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError, field_validator

load_dotenv()

st.set_page_config(page_title="Auditable FinTech Agent", page_icon="🛡️", layout="wide")
st.title("🛡️ Auditable FinTech Agent — DevFest Vizag 2026")
st.caption("All 5 Modes: Preset JSON · Live Form · Live Text · Camera Scan · Universal Batch (Images/PDF/TIF/Excel/ZIP) → Unified CSV")

SAMPLE_SCENARIOS = {
    "clean_pass": {
        "document_id": "FIN-2026-8841",
        "entity_name": "Vizag Marine Logistics Ltd.",
        "reporting_period": "Q3 2026",
        "currency": "USD",
        "total_assets": 250000.00,
        "total_liabilities": 150000.00,
        "shareholders_equity": 100000.00,
        "current_assets": 90000.00,
        "current_liabilities": 60000.00,
        "extraction_confidence": 0.96,
        "raw_notes": "Audited balance sheet extract. All schedules reconciled."
    },
    "self_correcting_schema": {
        "document_id": "FIN-2026-8842",
        "entity_name": "BayTech Cloud Systems",
        "reporting_period": "Q3 2026",
        "currency": "USD",
        "total_assets": "180,000.00 USD",
        "total_liabilities": 110000.00,
        "shareholders_equity": 70000.00,
        "current_assets": 65000.00,
        "current_liabilities": 50000.00,
        "extraction_confidence": 0.91,
        "raw_notes": "OCR export contains string formatting on total_assets requiring schema coercion."
    },
    "circuit_breaker_mismatch": {
        "document_id": "FIN-2026-8843",
        "entity_name": "Deccan Infra Holdings",
        "reporting_period": "Q3 2026",
        "currency": "USD",
        "total_assets": 500000.00,
        "total_liabilities": 310000.00,
        "shareholders_equity": 165000.00,
        "current_assets": 120000.00,
        "current_liabilities": 110000.00,
        "extraction_confidence": 0.88,
        "raw_notes": "Unreconciled intercompany loan of $25,000 missing from liabilities."
    }
}

class FinancialStatementSchema(BaseModel):
    document_id: str = Field(..., min_length=3)
    entity_name: str
    reporting_period: str
    currency: str = "USD"
    total_assets: float = Field(..., gt=0)
    total_liabilities: float = Field(..., ge=0)
    shareholders_equity: float
    current_assets: float = Field(..., ge=0)
    current_liabilities: float = Field(..., ge=0)
    extraction_confidence: float = Field(..., ge=0.0, le=1.0)

    @field_validator("total_assets", mode="before")
    @classmethod
    def reject_unclean_strings(cls, v):
        if isinstance(v, str):
            raise ValueError(f"Expected numeric float for total_assets, received raw string: '{v}'")
        return v

class LineItem(BaseModel):
    description: str
    amount: float

    @field_validator("amount", mode="before")
    @classmethod
    def clean_amt(cls, v):
        if v is None or v == "":
            return 0.0
        if isinstance(v, str):
            cleaned = re.sub(r"[^\d.-]", "", v)
            return float(cleaned) if cleaned else 0.0
        return v

class UniversalDocumentSchema(BaseModel):
    vendor_or_entity: str = Field(default="Unknown Entity")
    document_id: Optional[str] = Field(default="N/A")
    document_date: Optional[str] = Field(default="N/A")
    document_type: Optional[str] = Field(default="Invoice / Receipt")
    currency: Optional[str] = Field(default="INR")
    line_items: List[LineItem] = Field(default_factory=list)
    printed_subtotal: Optional[float] = Field(default=0.0, ge=0)
    tax_amount: Optional[float] = Field(default=0.0, ge=0)
    discount_amount: Optional[float] = Field(default=0.0, ge=0)
    reported_total: float = Field(..., gt=0)
    extraction_confidence: float = Field(default=0.90, ge=0.0, le=1.0)

    @field_validator("printed_subtotal", "tax_amount", "discount_amount", "reported_total", mode="before")
    @classmethod
    def sanitize_numbers(cls, v):
        if v is None or v == "":
            return 0.0
        if isinstance(v, str):
            cleaned = re.sub(r"[^\d.-]", "", v)
            return float(cleaned) if cleaned else 0.0
        return v
def run_statement_pipeline(raw_payload: dict, max_retries: int = 2) -> Tuple[dict, List[str]]:
    traces = []
    working = dict(raw_payload)
    validated = None

    for attempt in range(1, max_retries + 2):
        try:
            validated = FinancialStatementSchema(**working)
            traces.append(f"[Parser Agent] Attempt {attempt}: Schema validation PASSED.")
            break
        except ValidationError as exc:
            err_msg = exc.errors()[0]["msg"]
            traces.append(f"[Parser Agent] Attempt {attempt} CAUGHT ERROR -> {err_msg}")
            if attempt > max_retries:
                raise RuntimeError(f"Parser failed after {max_retries} retries: {err_msg}")
            traces.append(f"[Parser Agent] Triggering self-correction sanitizer (Retry {attempt}/{max_retries})...")
            for k in ["total_assets", "total_liabilities", "shareholders_equity"]:
                if isinstance(working.get(k), str):
                    working[k] = float(re.sub(r"[^\d.-]", "", working[k]))

    expected_assets = round(validated.total_liabilities + validated.shareholders_equity, 2)
    variance = round(validated.total_assets - expected_assets, 2)
    is_balanced = abs(variance) <= 0.01
    traces.append(f"[MCP Tool: verify_balance_sheet_equation] -> {'PASS' if is_balanced else 'FAIL'} (Variance: ${variance})")

    ratio = round(validated.current_assets / validated.current_liabilities, 2) if validated.current_liabilities > 0 else 0.0
    traces.append(f"[MCP Tool: calculate_liquidity_ratio] -> {'PASS' if ratio >= 1.20 else 'WARN'} (Ratio: {ratio})")

    reasons = []
    if not is_balanced:
        reasons.append(f"RULE-01 Mismatch: Assets (${validated.total_assets:,.2f}) != Liab+Eq (${expected_assets:,.2f}), Variance: ${variance:,.2f}")
    if ratio < 1.20:
        reasons.append(f"RULE-02 Low Liquidity: Current ratio {ratio} < 1.20")
    if validated.total_assets > 50000 and validated.extraction_confidence < 0.90:
        reasons.append(f"RULE-03 Low Confidence: {validated.extraction_confidence:.2f} < 0.90 on high-value statement")

    verdict = "HITL_ESCALATION" if reasons else "APPROVED"
    traces.append(f"[Circuit Breaker] {'TRIPPED -> HITL Escalation' if reasons else 'CLEAR -> Approved'}")

    row = {
        "file_name": validated.document_id,
        "document_type": "Balance Sheet",
        "vendor_or_entity": validated.entity_name,
        "document_id": validated.document_id,
        "document_date": validated.reporting_period,
        "currency": validated.currency,
        "items_sum": expected_assets,
        "tax": 0.0,
        "discount": 0.0,
        "reported_total": validated.total_assets,
        "expected_total": expected_assets,
        "variance": variance,
        "tax_structure": "BALANCE_SHEET_IDENTITY",
        "verdict": verdict,
        "notes": " | ".join(reasons) if reasons else "Verified OK"
    }
    return row, traces

def verify_universal_math(doc: UniversalDocumentSchema, policy_limit: float) -> dict:
    computed_items_sum = round(sum(i.amount for i in doc.line_items), 2) if doc.line_items else doc.printed_subtotal
    base = computed_items_sum if computed_items_sum > 0 else doc.reported_total

    hypotheses = {
        "TAX_EXCLUSIVE (Items + Tax - Discount)": round(base + doc.tax_amount - doc.discount_amount, 2),
        "TAX_INCLUSIVE (Items == Total)": round(base, 2),
        "TAX_EXCLUSIVE_SUBTOTAL (Subtotal + Tax - Discount)": round(doc.printed_subtotal + doc.tax_amount - doc.discount_amount, 2),
        "NET_DISCOUNT (Items - Discount)": round(base - doc.discount_amount, 2),
    }

    matched_structure = None
    expected_total = doc.reported_total
    variance = 0.0

    for name, val in hypotheses.items():
        if val <= 0:
            continue
        diff = round(doc.reported_total - val, 2)
        if abs(diff) <= 1.00:
            matched_structure = name
            expected_total = val
            variance = diff
            break

    reasons = []
    if not matched_structure:
        closest = min(hypotheses, key=lambda k: abs(doc.reported_total - hypotheses[k]))
        expected_total = hypotheses[closest]
        variance = round(doc.reported_total - expected_total, 2)
        matched_structure = "UNRECONCILED_MATH"
        reasons.append(f"Math Mismatch: Expected {expected_total}, got {doc.reported_total} (Variance: {variance})")

    if doc.reported_total > policy_limit:
        reasons.append(f"Exceeds Policy Limit ({doc.reported_total} > {policy_limit})")

    if doc.extraction_confidence < 0.85:
        reasons.append(f"Low Scan Clarity ({doc.extraction_confidence:.2f} < 0.85)")

    return {
        "items_sum": base,
        "expected_total": expected_total,
        "variance": variance,
        "tax_structure": matched_structure,
        "verdict": "HITL_ESCALATION" if reasons else "APPROVED",
        "reason": " | ".join(reasons) if reasons else "Verified OK"
    }
def extract_text_from_office_or_text(raw_bytes: bytes, filename: str) -> str:
    low = filename.lower()
    if low.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        lines = []
        for sheet in wb.sheetnames:
            ws = wb[sheet]
            for row in ws.iter_rows(values_only=True):
                if any(row):
                    lines.append(" | ".join(str(c) if c is not None else "" for c in row))
        return "\n".join(lines)
    elif low.endswith(".docx"):
        import docx
        doc = docx.Document(io.BytesIO(raw_bytes))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    else:
        return raw_bytes.decode("utf-8", errors="ignore")

def unpack_any_inputs(uploaded_files) -> List[tuple]:
    tasks = []
    image_exts = (".png", ".jpg", ".jpeg", ".webp")
    tiff_exts = (".tif", ".tiff")
    text_exts = (".csv", ".txt", ".json", ".md", ".xlsx", ".docx")

    def _route_single(raw_b: bytes, fname: str):
        low = fname.lower()
        short = Path(fname).name
        if low.endswith(tiff_exts):
            pil_img = Image.open(io.BytesIO(raw_b))
            buf = io.BytesIO()
            pil_img.convert("RGB").save(buf, format="PNG")
            tasks.append((short, "binary", buf.getvalue(), "image/png"))
        elif low.endswith(image_exts):
            ext = low.split(".")[-1]
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            tasks.append((short, "binary", raw_b, mime))
        elif low.endswith(".pdf"):
            tasks.append((short, "binary", raw_b, "application/pdf"))
        elif low.endswith(text_exts):
            tasks.append((short, "text", extract_text_from_office_or_text(raw_b, short), "text/plain"))

    for up in uploaded_files:
        if up.name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(up.getvalue())) as zf:
                for inner in sorted(zf.namelist()):
                    if not inner.startswith("__MACOSX") and not inner.endswith("/"):
                        _route_single(zf.read(inner), inner)
        else:
            _route_single(up.getvalue(), up.name)
    return tasks

def process_single_universal_task(task: tuple, policy_limit: float) -> dict:
    fname, mode, payload, mime = task
    prompt = (
        "Extract financial fields from this document into JSON with exact keys: "
        "vendor_or_entity (string), document_id (string), document_date (string), "
        "document_type (string), currency (string), "
        "line_items (list of objects with 'description' and 'amount' as float for each individual item), "
        "printed_subtotal (float: printed subtotal/taxable amount if shown, else 0), "
        "tax_amount (float: total tax/GST if printed, else 0), "
        "discount_amount (float: total discount/savings if printed, else 0), "
        "reported_total (float: final payable/total amount), "
        "extraction_confidence (float 0.0 to 1.0)."
    )
    try:
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        contents = [types.Part.from_bytes(data=payload, mime_type=mime), prompt] if mode == "binary" else [f"{prompt}\n\nDocument Content:\n{payload}"]
        resp = None
        for attempt in range(3):
            try:
                resp = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=contents,
                    config={"response_mime_type": "application/json"}
                )
                break
            except Exception as api_err:
                if "429" in str(api_err) and attempt < 2:
                    time.sleep(2 * (attempt + 1))
                else:
                    raise

        doc = UniversalDocumentSchema(**json.loads(resp.text))
        audit = verify_universal_math(doc, policy_limit)
        return {
            "file_name": fname,
            "document_type": doc.document_type,
            "vendor_or_entity": doc.vendor_or_entity,
            "document_id": doc.document_id,
            "document_date": doc.document_date,
            "currency": doc.currency,
            "items_sum": audit["items_sum"],
            "tax": doc.tax_amount,
            "discount": doc.discount_amount,
            "reported_total": doc.reported_total,
            "expected_total": audit["expected_total"],
            "variance": audit["variance"],
            "tax_structure": audit["tax_structure"],
            "verdict": audit["verdict"],
            "notes": audit["reason"]
        }
    except Exception as exc:
        return {
            "file_name": fname,
            "document_type": "UNREADABLE",
            "vendor_or_entity": "ERROR",
            "document_id": "-",
            "document_date": "-",
            "currency": "-",
            "items_sum": 0.0,
            "tax": 0.0,
            "discount": 0.0,
            "reported_total": 0.0,
            "expected_total": 0.0,
            "variance": 0.0,
            "tax_structure": "-",
            "verdict": "EXTRACTION_ERROR",
            "notes": str(exc)
        }

def render_csv_download(rows: List[dict], filename: str = "auditable_fintech_output.csv"):
    if not rows:
        return
    csv_buf = io.StringIO()
    writer = csv.DictWriter(csv_buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    st.download_button(
        label="⬇️ Download Output as CSV (Excel-Ready)",
        data=csv_buf.getvalue(),
        file_name=filename,
        mime="text/csv",
        type="primary",
        use_container_width=True
    )
input_mode = st.sidebar.radio(
    "Choose Input Mode",
    options=[
        "1. Preset Demo Scenarios (JSON)",
        "2. Live Interactive Form (Enter Numbers)",
        "3. Live Unstructured Text (Gemini Extraction)",
        "4. Live Camera Scan (Take Bill Photo)",
        "5. Universal Batch Upload (Any Format / ZIP)"
    ]
)

policy_limit = st.sidebar.number_input("Auto-Approval Policy Limit (₹ / $)", value=10000.0, step=1000.0)
workers = st.sidebar.slider("Parallel Workers (Batch Mode)", 1, 10, 5)

if input_mode == "4. Live Camera Scan (Take Bill Photo)":
    st.subheader("📸 Option 4: Live Camera Bill Scanner")
    cam = st.camera_input("Hold a receipt or bill in front of your camera and click Take Photo")
    if cam and st.button("🚀 Scan & Audit Captured Photo", type="primary"):
        if not os.getenv("GEMINI_API_KEY"):
            st.error("GEMINI_API_KEY is missing in Streamlit Secrets.")
        else:
            with st.spinner("Auditing captured bill..."):
                row = process_single_universal_task(("camera_capture.jpg", "binary", cam.getvalue(), cam.type), policy_limit)
                if row["verdict"] == "APPROVED":
                    st.success(f"✅ {row['vendor_or_entity']} ({row['currency']} {row['reported_total']}) -> APPROVED")
                else:
                    st.error(f"🛑 {row['vendor_or_entity']} -> {row['verdict']}: {row['notes']}")
                st.dataframe([row], use_container_width=True)
                render_csv_download([row], "camera_scan_audit.csv")

elif input_mode == "5. Universal Batch Upload (Any Format / ZIP)":
    st.subheader("📚 Option 5: Universal Batch Auditing (Images, PDF, TIF, Excel, CSV, Word, ZIP)")
    source_choice = st.radio(
        "Batch Source",
        ["⚡ Built-in Repo Batch (devfest_10_sample_bills.zip)", "📤 Upload Any Mix of Files or .ZIP"],
        horizontal=True
    )

    tasks = []
    if source_choice.startswith("⚡"):
        repo_zip = next((p for p in [Path("data/devfest_10_sample_bills.zip"), Path("devfest_10_sample_bills.zip")] if p.exists()), None)
        if repo_zip:
            class _FakeUpload:
                def __init__(self, p: Path):
                    self.name = p.name
                    self._data = p.read_bytes()
                def getvalue(self):
                    return self._data
            tasks = unpack_any_inputs([_FakeUpload(repo_zip)])
            st.success(f"📂 Loaded `{repo_zip}` (**{len(tasks)} files** ready).")
        else:
            st.warning("`devfest_10_sample_bills.zip` not found in repo.")
    else:
        uploads = st.file_uploader("Drop ANY mix of files or .ZIP folders here", accept_multiple_files=True)
        if uploads:
            tasks = unpack_any_inputs(uploads)

    if tasks:
        st.info(f"📦 **{len(tasks)} document(s)** ready across any format.")
        if st.button(f"🚀 Process All {len(tasks)} Documents & Generate CSV", type="primary"):
            if not os.getenv("GEMINI_API_KEY"):
                st.error("GEMINI_API_KEY is missing in Streamlit Secrets.")
            else:
                prog = st.progress(0)
                status = st.empty()
                rows_out = []
                done = 0

                with ThreadPoolExecutor(max_workers=workers) as ex:
                    futs = [ex.submit(process_single_universal_task, t, policy_limit) for t in tasks]
                    for f in as_completed(futs):
                        rows_out.append(f.result())
                        done += 1
                        prog.progress(done / len(tasks))
                        status.markdown(f"⚡ Processed **{done} / {len(tasks)}** files...")

                rows_out.sort(key=lambda r: r["file_name"])
                status.success(f"✅ Done! Processed **{len(rows_out)}** files into a single standardized CSV.")

                c1, c2, c3 = st.columns(3)
                c1.metric("Total Processed", len(rows_out))
                c2.metric("Approved ✅", sum(1 for r in rows_out if r["verdict"] == "APPROVED"))
                c3.metric("Flagged for Review 🛑", sum(1 for r in rows_out if r["verdict"] != "APPROVED"))

                st.dataframe(rows_out, use_container_width=True)
                render_csv_download(rows_out, "universal_batch_audit.csv")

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
        raw_doc = SAMPLE_SCENARIOS[scenario[0]]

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
            row_res, all_traces = run_statement_pipeline(raw_doc)
            for step in all_traces:
                if "CAUGHT ERROR" in step or "TRIPPED" in step:
                    st.warning(step)
                elif "self-correction" in step:
                    st.info(step)
                else:
                    st.success(step)

            st.divider()
            if row_res["verdict"] == "APPROVED":
                st.success(f"### ✅ FINAL VERDICT: {row_res['verdict']}")
            else:
                st.error(f"### 🛑 FINAL VERDICT: {row_res['verdict']}")
                st.write(f"**Escalation Reason:** {row_res['notes']}")

            render_csv_download([row_res], "statement_audit.csv")
