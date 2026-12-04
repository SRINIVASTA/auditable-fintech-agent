import csv
import io
import json
import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional

import streamlit as st
from PIL import Image
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, field_validator

load_dotenv()

st.set_page_config(page_title="Universal FinTech Audit Agent", page_icon="🛡️", layout="wide")

st.title("🛡️ Universal FinTech Audit Agent — DevFest Vizag 2026")
st.caption("Drop ANY file format (Images, PDF, TIF, Excel, CSV, Word, Text, or ZIP) → Auto-Verify → Export Single CSV")


# =====================================================================
# 1. UNIVERSAL SCHEMA (NORMALIZES ANY FINANCIAL DOCUMENT)
# =====================================================================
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


# =====================================================================
# 2. DETERMINISTIC MATH & POLICY VERIFIER
# =====================================================================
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
# =====================================================================
# 3. UNIVERSAL FILE NORMALIZER (HANDLES ANY FORMAT AUTOMATICALLY)
# =====================================================================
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
    """Unpacks any mix of images, PDFs, TIFs, Excel, CSV, Word, Text, or ZIPs into uniform tasks."""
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
            text_content = extract_text_from_office_or_text(raw_b, short)
            tasks.append((short, "text", text_content, "text/plain"))

    for up in uploaded_files:
        if up.name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(up.getvalue())) as zf:
                for inner in sorted(zf.namelist()):
                    if not inner.startswith("__MACOSX") and not inner.endswith("/"):
                        _route_single(zf.read(inner), inner)
        else:
            _route_single(up.getvalue(), up.name)

    return tasks


# =====================================================================
# 4. UNIVERSAL PARALLEL PROCESSOR -> UNIFIED CSV OUTPUT
# =====================================================================
policy_limit = st.sidebar.number_input("Auto-Approval Policy Limit (₹ / $)", value=10000.0, step=1000.0)
workers = st.sidebar.slider("Parallel Workers", 1, 10, 5)

source_choice = st.radio(
    "Input Source",
    ["📤 Upload Any Files or .ZIP (Images, PDF, TIF, Excel, CSV, Word, Text)", "⚡ Run Built-in Repo Batch (devfest_10_sample_bills.zip)"],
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
    uploads = st.file_uploader(
        "Drop ANY mix of files or .ZIP folders here (no format restrictions)",
        accept_multiple_files=True
    )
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

            def _process_one(task):
                fname, mode, payload, mime = task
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

            done = 0
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_process_one, t) for t in tasks]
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

            csv_buf = io.StringIO()
            writer = csv.DictWriter(csv_buf, fieldnames=list(rows_out[0].keys()))
            writer.writeheader()
            writer.writerows(rows_out)

            st.download_button(
                label="⬇️ Download Unified Output as CSV (Excel-Ready)",
                data=csv_buf.getvalue(),
                file_name="universal_audit_output.csv",
                mime="text/csv",
                type="primary",
                use_container_width=True
            )
