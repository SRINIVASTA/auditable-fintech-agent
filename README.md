Don't Copy

# 🛡️ Auditable FinTech Agent — Operational Execution & Audit Console
### Multimodal Financial Verification & Deterministic Agentic Guardrail Framework

This repository serves as a self-contained core framework for implementing fault-tolerant, auditable Agentic AI workflows, multimodal document extraction, and deterministic compliance verification within high-stakes financial auditing and enterprise expense governance.

The architecture is explicitly optimized to ingest any mix of unstructured financial documents—including live camera captures, scanned retail GST receipts (`.png`, `.jpg`, `.tif`), PDFs, spreadsheets (`.xlsx`, `.csv`), and `.zip` batch archives—validate extracted payloads through strict Pydantic self-correction guardrails, execute zero-hallucination deterministic arithmetic via Model Context Protocol (MCP) tools, and enforce Human-in-the-Loop (HITL) circuit breakers with unified CSV compliance exports.

### About

**Auditable FinTech AI Console** built with **Streamlit**, **Google Gemini 2.5 Flash Multimodal Vision**, **Pydantic Guardrails**, and **MCP Deterministic Finance Tools**. Features **parallel `.zip` batch auditing**, **universal tax-structure hypothesis testing**, and **one-click CSV compliance ledger exports**.

<img src="assets/desktop.png" width="100%" alt="Auditable FinTech Agent Desktop Execution Console">

### ⭐ Show Your Support

If you like the UI design, system architecture, or deterministic guardrail engineering behind **Auditable FinTech Agent** (built for **DevFest Vizag 2026**), please consider giving this repository a **Star ⭐** on GitHub! It helps showcase this work and motivates future builds.

---

## Architecture Overview

### System Data Flow Architecture
The diagram below illustrates how raw financial documents and batch archives flow through the multimodal perception, schema validation, and deterministic verification layers before reaching the compliance ledger:

```mermaid
flowchart TD
    subgraph Input_Ingestion_Layer [Input & Batch Ingestion Layer]
        A[Camera / Batch ZIP / PDF / TIF / Excel] e1@-->|Unpack & Normalize Bytes| B[app.py<br>Parallel ThreadPool Gateway]
    end

    subgraph Multimodal_Extraction_Layer [Multimodal Perception Layer]
        B e2@-->|Vision / Text Payload| C[Gemini 2.5 Flash<br>Structured JSON Extractor]
        C e3@-->|Raw Extracted Payload| D[Pydantic Guardrails<br>UniversalDocumentSchema]
        D e4@-->|Dirty Currency / Nulls| D1[Bounded Sanitizer & Retry Loop]
        D1 e5@--> D
    end

    subgraph Deterministic_MCP_Layer [Deterministic Verification Engine]
        D e6@-->|Typed Financial Payload| E[finance_tools.py<br>MCP Deterministic Math Engine]
        E e7@-->|Test Universal Tax & Balance Rules| F{Circuit Breaker & Policy Engine<br>Math + Spend Cap + Clarity}
    end

    subgraph Compliance_Audit_Layer [Audit & Human-in-the-Loop Layer]
        F e8@-->|All Checks Pass| G[APPROVED<br>Auto-Cleared Transaction]
        F e9@-->|Variance / Over Limit / Low Clarity| H[HITL_ESCALATION<br>Flagged for Human Auditor]
        G e10@--> I[(Unified Audit Ledger<br>CSV & JSON Compliance Export)]
        H e10@--> I
    end

    %% Running Flow Animation Definitions
    e1@{ animate: true }
    e2@{ animate: true }
    e3@{ animate: true }
    e4@{ animate: true }
    e5@{ animate: true }
    e6@{ animate: true }
    e7@{ animate: true }
    e8@{ animate: true }
    e9@{ animate: true }
    e10@{ animate: true }

    %% Clean Light-Friendly Subgraph Styling (No Black Boxes)
    style Input_Ingestion_Layer fill:#f4f6f9,stroke:#90a4ae,stroke-width:1.5px,color:#1a1a1a
    style Multimodal_Extraction_Layer fill:#e3f2fd,stroke:#1976d2,stroke-width:2px,color:#1a1a1a
    style Deterministic_MCP_Layer fill:#fff8e1,stroke:#f9a825,stroke-width:2px,color:#1a1a1a
    style Compliance_Audit_Layer fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a
```

### Anomaly & Circuit Breaker Decision Logic
The deterministic verification engine classifies document outcomes based on mathematical identities and policy thresholds rather than probabilistic LLM guesses:

```mermaid
flowchart TD
    Start[Validated Financial Payload] --> Math_Eval{Evaluate Deterministic Math<br>MCP Hypothesis Engine}
    
    Math_Eval -->|Matches Tax-Exclusive or<br>Tax-Inclusive Identity| Policy_Check{Check Spend Cap &<br>OCR Confidence}
    Math_Eval -->|Variance > Tolerance| Escalate_Math[TRIP CIRCUIT BREAKER<br>Unreconciled Math Mismatch]
    
    Policy_Check -->|Total > Policy Cap or<br>Confidence < 0.85| Escalate_Policy[TRIP CIRCUIT BREAKER<br>Policy / Clarity Escalation]
    Policy_Check -->|Within Policy & High Clarity| Approve[APPROVED<br>Verified OK]
    
    Escalate_Math --> Ledger[Write Standardized Audit Record & Export CSV]
    Escalate_Policy --> Ledger
    Approve --> Ledger

    %% Clean Light-Friendly Node Styling (No Black Boxes)
    style Start fill:#e3f2fd,stroke:#1976d2,stroke-width:2px,color:#1a1a1a
    style Math_Eval fill:#fff8e1,stroke:#f57c00,stroke-width:1.5px,color:#1a1a1a
    style Policy_Check fill:#fff8e1,stroke:#f57c00,stroke-width:1.5px,color:#1a1a1a
    style Escalate_Math fill:#ffebee,stroke:#d32f2f,stroke-width:2px,color:#1a1a1a
    style Escalate_Policy fill:#fbe9e7,stroke:#e64a19,stroke-width:1.5px,color:#1a1a1a
    style Approve fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a
    style Ledger fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px,color:#1a1a1a
```

---

## Repository Tree

```text
auditable-fintech-agent/
│
├── app.py                              # All-in-one Streamlit execution console, parallel worker & CSV exporter
├── requirements.txt                    # Localized inference, schema validation & document parsing packages
│
├── data/
│   ├── sample_invoice.json             # Preset financial statement scenarios (Pass, Retry, Circuit Breaker)
│   ├── compliance_rules.md             # Enterprise audit & underwriting policy rules
│   └── devfest_10_sample_bills.zip     # Built-in 10-bill mixed batch (PNG, JPG, TIF) for 1-click testing
│
├── agents/
│   ├── __init__.py
│   ├── schemas.py                      # Strict Pydantic guardrails & currency/null sanitizers
│   ├── parser_agent.py                 # Bounded self-correction retry loop
│   ├── policy_agent.py                 # Compliance rule evaluator & HITL router
│   └── audit_logger.py                 # SQLite + JSONL persistence & CSV export helpers
│
└── mcp_server/
    ├── __init__.py
    └── finance_tools.py                # Deterministic MCP tools (Balance Sheet, Liquidity & Universal Bill Math)
```

---

## Core System Architecture Breakdown

### 🤖 Multimodal Perception & Guardrail Layer (`app.py` / `agents/schemas.py`)
* **Universal File Normalizer:** Unpacks `.zip` archives, converts `.tif`/`.tiff` scanner dumps into browser-renderable PNGs, parses Excel/Word/CSV text, and routes binary images/PDFs to **Google Gemini 2.5 Flash**.
* **Pydantic Sanitizers:** Strips currency symbols (`₹`, `$`, commas) and coerces missing `null` tax/discount fields to `0.0` before deterministic evaluation begins.

### 🧮 Deterministic MCP Verification Engine (`mcp_server/finance_tools.py`)
* **`verify_bill_math`:** Tests universal retail and B2B accounting structures (**Tax-Exclusive**, **Tax-Inclusive**, and **Net Discount**) in pure Python so the LLM never guesses arithmetic.
* **`verify_balance_sheet_equation` & `calculate_liquidity_ratio`:** Enforces `Assets == Liabilities + Equity` and minimum working capital thresholds with zero probabilistic drift.

### 🎨 User Interface & Parallel Execution Layer (`app.py`)
* **`ThreadPoolExecutor` Batch Engine:** Processes 10 to 100+ mixed receipts concurrently with live progress tracking, KPI summary cards, and exception isolation.
* **Unified CSV Compliance Export:** Normalizes every audited document—whether `APPROVED` or flagged for `HITL_ESCALATION`—into a single downloadable Excel-ready CSV audit report.

---

## Getting Started: Local Deployment Lifecycle

Follow these three terminal commands to install dependencies and launch the execution console locally:

```bash
# 1. Install localized inference, schema validation, and document parsing packages
pip install -r requirements.txt

# 2. Configure your Gemini API key locally (or via .streamlit/secrets.toml)
export GEMINI_API_KEY="your_gemini_api_key_here"

# 3. Initialize the real-time operational execution console dashboard
streamlit run app.py --server.port 8501
```

Once running, access the console in your browser at 👉 **http://localhost:8501**

---

## Disclaimer

This project is a financial auditing and agentic guardrail framework intended strictly for educational, research, and proof-of-concept demonstration purposes. It should not be used for live regulatory filings, automated payment disbursements, or statutory tax compliance without independent human audit verification.

Users are responsible for securing their own `GEMINI_API_KEY` credentials locally (such as within `.streamlit/secrets.toml` or `.env`) and adhering to Google Gemini API rate limits and terms of service.

---

## 🛡️ License, Copyright & Compliance Notices

**All Rights Reserved © 2026 T A Srinivas.**

> **Strict Intellectual Property Notice:** This repository is strictly for portfolio viewing and technical evaluation purposes. **DO NOT COPY, CLONE, FORK, OR REDISTRIBUTE** this source code, architecture, or documentation. Stolen copies or unauthorized forks will be reported immediately for a **GitHub DMCA copyright takedown**.

For corporate licensing, enterprise deployment, or commercial inquiries, please contact **`tasrinivass@gmail.com`**.

* **Lead Architect & Developer:** [Srinivasta](https://github.com)

### 🌐 Let’s Connect

[![LinkedIn](https://img.shields.io/badge/LinkedIn-0077B5?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/srinivas-t-a-557637119/)
[![Kaggle](https://img.shields.io/badge/Kaggle-20BEFF?style=for-the-badge&logo=kaggle&logoColor=white)](https://www.kaggle.com/srinivasta)
[![Email](https://img.shields.io/badge/Email-D14836?style=for-the-badge&logo=gmail&logoColor=white)](mailto:tasrinivass@gmail.com)
[![GitHub](https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/srinivasta)
[![Website](https://img.shields.io/badge/Website-000000?style=for-the-badge&logo=website&logoColor=white)](https://srinivasta.github.io)

💡 Engineered with deterministic verification logic to bridge the gap between unstructured, degraded financial documents and auditable compliance records.
