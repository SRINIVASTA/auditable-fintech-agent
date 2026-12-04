import re
from typing import Tuple, List
from pydantic import ValidationError
from agents.schemas import FinancialStatementSchema

def run_parser_with_guardrails(raw_payload: dict, max_retries: int = 2) -> Tuple[FinancialStatementSchema, List[str]]:
    """
    Validates extracted financial payload against Pydantic schema.
    If an error occurs, logs the exact error and runs a bounded self-correction pass.
    """
    trace_logs = []
    working_data = dict(raw_payload)

    for attempt in range(1, max_retries + 2):
        try:
            validated = FinancialStatementSchema(**working_data)
            trace_logs.append(f"[Parser Agent] Attempt {attempt}: Schema validation PASSED.")
            return validated, trace_logs
        except ValidationError as exc:
            error_msg = exc.errors()[0]["msg"]
            trace_logs.append(f"[Parser Agent] Attempt {attempt} CAUGHT ERROR -> {error_msg}")

            if attempt > max_retries:
                raise RuntimeError(f"Parser failed after {max_retries} retries: {error_msg}")

            # Self-correction step: sanitize formatted currency strings
            trace_logs.append(f"[Parser Agent] Triggering self-correction sanitizer (Retry {attempt}/{max_retries})...")
            for key in ["total_assets", "total_liabilities", "shareholders_equity"]:
                if isinstance(working_data.get(key), str):
                    cleaned = re.sub(r"[^\d.-]", "", working_data[key])
                    working_data[key] = float(cleaned)

    raise RuntimeError("Unexpected parser exit.")
