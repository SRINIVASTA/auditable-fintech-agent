from typing import Literal, List, Optional
from pydantic import BaseModel, Field, field_validator

class FinancialStatementSchema(BaseModel):
    document_id: str = Field(..., min_length=5)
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

class AuditDecision(BaseModel):
    document_id: str
    verdict: Literal["APPROVED", "HITL_ESCALATION"]
    matched_rules: List[str]
    deterministic_checks: dict
    escalation_reason: Optional[str] = None
