"""Validate observable evidence links and deterministic calculation results.

This is structural/provenance validation, not a claim of semantic financial truth.
Gold-label evaluation and human source review check whether a quoted number really
represents the requested company, period and accounting metric.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


class ReportValidationError(ValueError):
    """Only safe error codes are exposed; model output is not echoed in errors."""


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(min_length=1, max_length=300)
    value: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=50)
    evidence_ids: list[str] = Field(min_length=1, max_length=30)
    statement: str = Field(min_length=1, max_length=3000)

    @field_validator("value")
    @classmethod
    def finite_decimal(cls, value: str) -> str:
        try:
            if not Decimal(value).is_finite():
                raise ValueError("A finite decimal value is required")
        except InvalidOperation as exc:
            raise ValueError("A finite decimal value is required") from exc
        return value

    @field_validator("evidence_ids")
    @classmethod
    def unique_evidence(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value) or len(value) != len(set(value)):
            raise ValueError("Evidence references must be nonempty and unique")
        return value


class Fact(_Record):
    company: str = Field(min_length=1, max_length=300)
    report_period: str = Field(min_length=1, max_length=100)


class Calculation(_Record):
    calculation_id: str = Field(min_length=1, max_length=100)


class AnalysisReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answerable: StrictBool
    facts: list[Fact] = Field(max_length=50)
    calculations: list[Calculation] = Field(max_length=50)
    judgments: list[str] = Field(max_length=30)
    missing_evidence: list[str] = Field(max_length=30)
    missing_evidence_ids: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("missing_evidence_ids")
    @classmethod
    def unique_missing_evidence(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value) or len(value) != len(set(value)):
            raise ValueError("Missing-context references must be nonempty and unique")
        return value


def validate_report(
    content: str | dict,
    evidence: dict[str, dict],
    calculations: dict[str, dict],
    selected_documents: list[dict] | None = None,
) -> dict:
    """Reject unseen citations and unexecuted/mismatched calculations.

    Empty, explicitly unanswerable reports are valid only when they identify what
    evidence is missing. A value's meaning in the source still needs evaluation.
    """
    try:
        payload = json.loads(content) if isinstance(content, str) else content
        report = AnalysisReport.model_validate(payload)
    except (ValueError, TypeError) as exc:
        raise ReportValidationError("invalid_report_schema") from exc

    if any(not value.strip() for value in report.judgments + report.missing_evidence):
        raise ReportValidationError("empty_report_statement")
    if report.answerable:
        if report.missing_evidence or report.missing_evidence_ids or not (
            report.facts or report.calculations
        ):
            raise ReportValidationError("answerable_report_has_no_complete_evidence")
    elif not report.missing_evidence:
        raise ReportValidationError("unanswerable_report_must_identify_missing_evidence")

    # Numeric claims belong in evidence-bearing fields, not free-text interpretation.
    # Dates and numbered company names can instead be expressed in facts/statements.
    if any(any(character.isdigit() for character in item) for item in report.judgments):
        raise ReportValidationError("numeric_judgment_requires_evidence_bearing_record")

    used_evidence: set[str] = set()
    for record in report.facts + report.calculations:
        if any(identifier not in evidence for identifier in record.evidence_ids):
            raise ReportValidationError("citation_not_read_in_current_task")
        used_evidence.update(record.evidence_ids)

    if any(identifier not in evidence for identifier in report.missing_evidence_ids):
        raise ReportValidationError("missing_context_not_read_in_current_task")
    missing_sources_mode = None
    if not report.answerable:
        if report.missing_evidence_ids:
            missing_sources_mode = "model_selected"
        else:
            # A refusal can have no numerical records. Preserve the actual observed
            # context without inventing a numeric fact just to carry its citation.
            report.missing_evidence_ids = sorted(evidence)
            missing_sources_mode = "observed_context"
        used_evidence.update(report.missing_evidence_ids)

    for fact in report.facts:
        matching_source = False
        for identifier in fact.evidence_ids:
            source = evidence[identifier]
            document = source.get("document", {})
            source_company = source.get("company", document.get("company"))
            source_period = source.get("report_period", document.get("report_period"))
            source_text = source.get("raw_text", source.get("text", ""))
            prior_year_visible = bool(
                re.fullmatch(r"\d{4}", fact.report_period)
                and re.search(rf"(?<!\d){re.escape(fact.report_period)}(?!\d)", source_text)
            )
            # Annual reports may legitimately contain prior-year/re-stated columns.
            # The year must be visible in the actual fragment, not merely guessed.
            # Gold evaluation still verifies which column the value belongs to.
            if source_company == fact.company and (
                str(source_period) == fact.report_period or prior_year_visible
            ):
                matching_source = True
                break
        if not matching_source:
            raise ReportValidationError("fact_company_or_period_does_not_match_source")

    used_calculations = {}
    for record in report.calculations:
        actual = calculations.get(record.calculation_id)
        if not actual or not actual.get("ok", True):
            raise ReportValidationError("calculation_not_executed_in_current_task")
        try:
            result_matches = Decimal(record.value) == Decimal(str(actual["result"]))
        except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
            raise ReportValidationError("invalid_calculation_record") from exc
        if not result_matches or record.unit != actual.get("unit"):
            raise ReportValidationError("calculation_value_or_unit_mismatch")
        actual_evidence = set(actual.get("evidence_ids", []))
        if not actual_evidence or not actual_evidence.issubset(set(record.evidence_ids)):
            raise ReportValidationError("calculation_original_evidence_not_cited")
        used_calculations[record.calculation_id] = actual

    result = report.model_dump()
    result["sources"] = [
        {**evidence[identifier], "evidence_id": identifier}
        for identifier in sorted(used_evidence)
    ]
    result["calculation_records"] = used_calculations
    result["selected_documents"] = list(selected_documents or [])
    if missing_sources_mode is not None:
        result["missing_evidence_sources_mode"] = missing_sources_mode
    return result


def render_report_markdown(report: dict | None) -> str:
    """Render the public report, retaining source IDs for UI drill-down."""
    if not report:
        return "本次未生成通过校验的报告。"
    lines = ["## 企业情报分析报告", ""]
    lines += [f"是否能够完整回答：{'是' if report['answerable'] else '否'}", ""]
    for title, key in (("事实", "facts"), ("计算结果", "calculations")):
        lines += [f"### {title}", ""]
        for item in report[key]:
            refs = "、".join(item["evidence_ids"])
            calc = f"；计算记录 {item['calculation_id']}" if key == "calculations" else ""
            lines.append(f"- {item['statement']}（{item['value']} {item['unit']}；证据 {refs}{calc}）")
        if not report[key]:
            lines.append("暂无已核实记录。")
        lines.append("")
    for title, key in (("解释判断", "judgments"), ("缺少的证据与限制", "missing_evidence")):
        lines += [f"### {title}", ""]
        lines += [f"- {item}" for item in report[key]] or ["暂无。"]
        lines.append("")
    lines += ["### 来源", ""]
    for source in report.get("sources", []):
        document = source.get("document", {})
        company = source.get("company", document.get("company", ""))
        title = source.get("title", document.get("title", source.get("doc_id", "")))
        url = source.get("url", source.get("source_url", document.get("source_url", "")))
        pdf_page = source.get("pdf_page", "未标明")
        printed_page = source.get("printed_page", "未确认")
        linked_title = f"[{title}]({url})" if url else title
        lines.append(
            f"- {source['evidence_id']}：{company} {linked_title}，"
            f"PDF 页 {pdf_page}；印刷页 {printed_page}。"
        )
    if not report.get("sources"):
        lines.append("尚未读取可引用页内证据；以下目录仅说明本次工具确认的资料范围。")
        for document in report.get("selected_documents", []):
            lines.append(
                f"- {document.get('company', '')} {document.get('report_period', '')}："
                f"{document.get('title', document.get('doc_id', ''))}。"
            )
    return "\n".join(lines)
