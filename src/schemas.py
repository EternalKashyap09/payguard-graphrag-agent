"""Validated input and output contracts for investigations."""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    case_id: str
    user_id: str
    card_id: str
    device_id: str
    ip_address: str
    merchant_id: str
    merchant_note: str = ""
    amount: float = Field(ge=0)
    ts: str
    chargeback: bool = False
    flagged_merchant: bool = False
    account_age_days: int = Field(default=365, ge=0)
    device_first_seen: bool = False


class InvestigationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    decision: Literal["APPROVE", "REVIEW", "DECLINE"]
    confidence: float = Field(ge=0.0, le=1.0)
    cited_policy_ids: List[str] = Field(default_factory=list)
    graph_evidence: List[str] = Field(default_factory=list)
    tool_trace: List[Dict[str, Any]] = Field(default_factory=list)
    reasoning_summary: str = Field(min_length=1)
    mode: Literal["mock", "live"] = "mock"
