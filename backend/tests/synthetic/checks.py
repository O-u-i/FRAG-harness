"""Test-only assertions, separate from historical receipt validation."""
from typing import Literal

from pydantic import Field

from frag_api.schemas.workflow import Digest, EvidenceReference, SafeModel


class SyntheticContext(SafeModel):
    """Model-free test assertions, never an FC financial contract or outbound approval."""
    evidence: tuple[EvidenceReference, ...] = Field(default=(), max_length=10)
    plan_revision: Digest | None = Field(default=None, alias="planRevision")
    plan_evidence: EvidenceReference | None = Field(default=None, alias="planEvidence")
    constraints_revision: Digest | None = Field(default=None, alias="constraintsRevision")
    financial_foundation_complete: bool = Field(default=False, alias="financialFoundationComplete", strict=True)
    economic_evidence: EvidenceReference | None = Field(default=None, alias="economicEvidence")
    missing_economic_facts: tuple[Literal["cash_stocks", "liability_balances", "dated_obligations"], ...] = Field(
        default=("cash_stocks", "liability_balances", "dated_obligations"), alias="missingEconomicFacts", max_length=3)


class CheckResult(SafeModel):
    evidence: Literal["passed", "failed", "unknown"]
    numbers: Literal["passed", "failed", "unknown"]
    constraints: Literal["passed", "failed", "unknown"]
    reasoning: Literal["passed", "failed", "unknown"]
    suitability: Literal["passed", "failed", "unknown"]
