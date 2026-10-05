"""Bounded verification requests and reports backed by executed saved checks."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from enterprise_agent.tools import number

VerificationStatus = Literal[
    "supported", "contradicted", "insufficient_evidence", "needs_human_review",
]
IssueType = Literal[
    "missing_source_metadata", "parse_error", "context_omission",
    "company_or_period_mismatch", "unit_or_metric_mismatch", "calculation_error",
    "unsupported_citation",
]

STATUS_CONDITIONS = {
    "supported": "实际原文中的明确单行指标、单位、数据年度和指定限定条件吻合，或提交片段与原文逐项一致；只支持列出的检查字段，不表示自由解释或整个PDF已确认。",
    "contradicted": "原文明确可对照的值、单位、公司或报告期与提交说法冲突，或确定性运算结果不同；限于已执行检查。",
    "insufficient_evidence": "未读到证据，或证据没有该指标/限定条件；检索未命中不等于事实错误。",
    "needs_human_review": "多列或表格关系不清、口径无法自动判断、解析与原文有差异，或文本解释需要人工判断。",
}


class _Bounded(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VerificationCalculation(_Bounded):
    operation: Literal["add", "subtract", "multiply", "divide", "percentage", "growth_rate"]
    operands: list[str] = Field(min_length=2, max_length=10)
    unit: str = Field(default="数值", max_length=30)
    decimal_places: int | None = Field(default=None, ge=0, le=10, strict=True)
    expected_value: str = Field(min_length=1, max_length=80)
    expected_unit: str = Field(min_length=1, max_length=30)

    @field_validator("operands")
    @classmethod
    def finite_operands(cls, values):
        for value in values:
            number(value)
        return values

    @field_validator("expected_value")
    @classmethod
    def finite_expected(cls, value):
        number(value)
        return value


class VerificationClaim(_Bounded):
    claim_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    statement: str = Field(min_length=1, max_length=3000)
    claim_kind: Literal["numeric_fact", "fragment_fidelity", "calculation", "contextual_statement"]
    company: str | None = Field(default=None, min_length=1, max_length=300)
    report_period: str | None = Field(default=None, min_length=1, max_length=100)
    source_version: str | None = Field(default=None, min_length=1, max_length=128)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    row_label: str | None = Field(default=None, min_length=1, max_length=300)
    value: str | None = Field(default=None, min_length=1, max_length=80)
    unit: str | None = Field(default=None, min_length=1, max_length=30)
    submitted_text: str | None = Field(default=None, min_length=1, max_length=24000)
    calculation: VerificationCalculation | None = None
    required_context: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("value")
    @classmethod
    def finite_value(cls, value):
        if value is not None:
            number(value)
        return value

    @field_validator("evidence_ids", "required_context")
    @classmethod
    def bounded_strings(cls, values):
        if any(not value.strip() or len(value) > 500 for value in values):
            raise ValueError("References/context must be nonempty and at most 500 characters")
        if len(set(values)) != len(values):
            raise ValueError("Duplicate reference/context")
        return values


def normalize_claims(claims) -> dict[str, VerificationClaim]:
    if not isinstance(claims, (list, tuple)) or not 1 <= len(claims) <= 10:
        raise ValueError("Verification requires 1..10 individual claims")
    parsed = [value if isinstance(value, VerificationClaim)
              else VerificationClaim.model_validate(value) for value in claims]
    if len({value.claim_id for value in parsed}) != len(parsed):
        raise ValueError("Duplicate claim_id")
    return {value.claim_id: value for value in parsed}


class VerificationReport(_Bounded):
    record_ids: list[str] = Field(min_length=1, max_length=10)
    summary: str = Field(min_length=1, max_length=3000)

    @field_validator("record_ids")
    @classmethod
    def unique_records(cls, values):
        if any(not value.strip() or len(value) > 100 for value in values):
            raise ValueError("Invalid record identifier")
        if len(set(values)) != len(values):
            raise ValueError("Duplicate record identifier")
        return values


class VerificationValidationError(ValueError):
    """Safe report validation error; model-provided judgments cannot mint checks."""


def validate_verification_report(content, service) -> dict:
    try:
        payload = json.loads(content) if isinstance(content, str) else content
        parsed = VerificationReport.model_validate(payload)
    except (ValueError, TypeError) as exc:
        raise VerificationValidationError("invalid_verification_report_schema") from exc
    if any(identifier not in service.saved_records for identifier in parsed.record_ids):
        raise VerificationValidationError("verification_record_not_saved_in_current_task")
    records = [service.saved_records[identifier] for identifier in parsed.record_ids]
    claim_ids = [record["claim_id"] for record in records]
    if len(set(claim_ids)) != len(claim_ids) or set(claim_ids) != set(service.claims):
        raise VerificationValidationError("every_claim_requires_one_saved_verification_record")
    sources = {}
    for record in records:
        if (record["task_id"] != service.task_id or record["session_id"] != service.session_id
                or record["publication_status"] != "candidate_only"):
            raise VerificationValidationError("verification_record_scope_mismatch")
        for evidence in record["evidence"]:
            sources[evidence["evidence_id"]] = evidence
    # Free-text summary is explicitly a model explanation, never a correctness label.
    return {"report_kind": "knowledge_verification", "records": records,
            "summary": parsed.summary, "summary_kind": "model_explanation_not_verification",
            "publication_status": "candidate_only", "sources": list(sources.values()),
            "status_conditions": STATUS_CONDITIONS}


def render_verification_report(report: dict) -> str:
    lines = ["知识核验记录（候选，尚未发布为长期记忆）"]
    for record in report.get("records", []):
        lines.extend([f"\n{record['claim_id']}：{record['statement']}",
                      f"结果：{record['status']}；检查：{', '.join(record['check_methods'])}",
                      f"建议：{record.get('suggestion') or '无自动修订建议'}"])
        for evidence in record.get("evidence", []):
            lines.append(f"出处：{evidence['doc_id']}，PDF页{evidence['pdf_page']}，"
                         f"行{evidence['line_start']}-{evidence['line_end']}，"
                         f"版本{evidence.get('source_version')}")
    lines.append("\n模型说明（不作为正确性证明）：" + report.get("summary", ""))
    return "\n".join(lines)
