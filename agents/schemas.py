import re
from typing import Literal, List, Optional
from pydantic import BaseModel, Field, field_validator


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


class BillLineItem(BaseModel):
    description: str
    amount: float


class ScannedBillSchema(BaseModel):
    vendor_name: str
    bill_number: Optional[str] = "UNKNOWN"
    bill_date: Optional[str] = "UNKNOWN"
    currency: Optional[str] = "INR"
    line_items: List[BillLineItem] = Field(default_factory=list)
    subtotal: Optional[float] = Field(default=0.0, ge=0)
    tax_amount: Optional[float] = Field(default=0.0, ge=0)
    discount_amount: Optional[float] = Field(default=0.0, ge=0)
    grand_total: float = Field(..., gt=0)
    extraction_confidence: float = Field(default=0.90, ge=0.0, le=1.0)

    @field_validator("subtotal", "tax_amount", "discount_amount", "grand_total", mode="before")
    @classmethod
    def clean_currency_strings(cls, v):
        if v is None or v == "":
            return 0.0
        if isinstance(v, str):
            cleaned = re.sub(r"[^\d.-]", "", v)
            return float(cleaned) if cleaned else 0.0
        return v


class AuditDecision(BaseModel):
    document_id: str
    verdict: Literal["APPROVED", "HITL_ESCALATION"]
    matched_rules: List[str]
    deterministic_checks: dict
    escalation_reason: Optional[str] = None
