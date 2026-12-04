import json
from datetime import datetime, timezone
from pathlib import Path
from agents.schemas import FinancialStatementSchema, AuditDecision

AUDIT_LOG_PATH = Path("audit_trail.jsonl")

def write_audit_record(
    statement: FinancialStatementSchema,
    decision: AuditDecision,
    execution_trace: list[str]
) -> dict:
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "document_id": statement.document_id,
        "entity_name": statement.entity_name,
        "verdict": decision.verdict,
        "escalation_reason": decision.escalation_reason,
        "deterministic_checks": decision.deterministic_checks,
        "execution_trace": execution_trace
    }
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return record
