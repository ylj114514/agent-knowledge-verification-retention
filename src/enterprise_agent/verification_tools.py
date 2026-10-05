"""Conservative source checks layered onto the existing traceable RAG tools."""

from __future__ import annotations

import hashlib
import io
import re
from decimal import DecimalException
from pathlib import Path
from uuid import uuid4

from enterprise_agent.rag_tools import RAGToolService
from enterprise_agent.tools import AMOUNT_UNITS, deterministic_calculate, number
from enterprise_agent.verification import normalize_claims
from enterprise_agent.verification_store import VerificationStore

_NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?![\w.])")
_UNIT = re.compile(r"百万元|亿元|万元|千元|元|%|％")
_NEW_TOOLS = {
    "read_source_page", "read_evidence_context", "check_claim", "save_verification_record",
}


def _compact(value):
    return "".join(value.split())


def _normalized(value):
    return "\n".join(line.rstrip() for line in value.replace("\r\n", "\n").splitlines()).strip()


def _line_content(value):
    """Collapse horizontal runs, preserving every line and numeric token boundary."""
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip()
                     for line in value.replace("\r\n", "\n").splitlines()).strip()


class VerificationToolService(RAGToolService):
    def __init__(self, catalog, allowed_doc_ids, store, task_id, session_id, index,
                 claims, retrieval_options=None, *, runtime_dir=None):
        super().__init__(catalog, allowed_doc_ids, store, task_id, session_id, index,
                         retrieval_options)
        self.claims = normalize_claims(claims)
        self.checks = {}
        self.saved_records = {}
        runtime = Path(runtime_dir) if runtime_dir is not None else catalog.root / "runtime"
        self.verification_store = VerificationStore(runtime / "verification.sqlite3")
        self._source_pages = {}

    def _source_page(self, doc_id, pdf_page):
        self._check_document(doc_id)
        if type(pdf_page) is not int or pdf_page < 1:
            raise ValueError("pdf_page must be a positive integer")
        document = self.catalog._documents[doc_id]
        relative = document.get("pdf_path") or document.get("raw_path")
        if not relative:
            raise ValueError("Registered original source file is missing")
        path = (self.catalog.root / relative).resolve()
        if not path.is_relative_to((self.catalog.root / "data" / "raw").resolve()):
            raise ValueError("Original source must stay within data/raw")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != document.get("sha256"):
            raise ValueError("Original source hash differs from registered source version")
        # Recheck bytes on every access; a prior cache must not hide source drift.
        key = (doc_id, pdf_page, digest)
        if key in self._source_pages:
            return self._source_pages[key]
        if path.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            if pdf_page > len(reader.pages):
                raise ValueError("Original PDF page does not exist")
            text = reader.pages[pdf_page - 1].extract_text(extraction_mode="layout") or ""
            extraction_method = "pypdf_layout_reextraction"
        elif path.suffix.lower() == ".txt" and document.get("is_synthetic"):
            if pdf_page != 1:
                raise ValueError("Synthetic text fixture has one logical page")
            text = raw.decode("utf-8-sig")
            extraction_method = "synthetic_utf8_text_not_pdf"
        else:
            raise ValueError("Only registered PDFs or explicitly synthetic text are supported")
        stored_page = next((page for page in self.catalog._pages(doc_id)
                            if page["pdf_page"] == pdf_page), None)
        if stored_page is None:
            raise ValueError("Registered parsed page does not exist")
        lines = text.splitlines()
        result = {
            "ok": True, "evidence_id": f"source:{digest[:20]}:{doc_id}:p{pdf_page}:L1-{len(lines)}",
            "doc_id": doc_id, "document": self.catalog.list_documents([doc_id])[0],
            "company": document.get("company"), "report_period": str(document.get("report_period")),
            "url": document.get("url"), "sha256": digest, "source_version": digest,
            "pdf_page": pdf_page, "printed_page": stored_page.get("printed_page"),
            "line_start": 1, "line_end": len(lines), "raw_text": text,
            "text": "\n".join(f"L{i}: {line}" for i, line in enumerate(lines, 1)),
            "extraction_method": extraction_method, "source_file_hash_verified": True,
            "parsed_page_matches_reextraction": _normalized(text) == _normalized(stored_page["text"]),
            "normalized_text_equal": _line_content(text) == _line_content(stored_page["text"]),
            "normalization": "linewise_horizontal_space_runs_to_one_preserve_lines_and_tokens",
            "layout_equal": _normalized(text) == _normalized(stored_page["text"]),
            "layout_not_verified": True,
            "parse_status": stored_page.get("parse_status", "unknown"),
            "is_synthetic": bool(document.get("is_synthetic")),
            "index_version": self.index_version,
            "notice": "重新抽取文本并核对文件哈希；文本一致不证明原PDF表格视觉和行列关系已人工核实。",
        }
        self._source_pages[key] = result
        return result

    def _read_source_page(self, doc_id, pdf_page):
        source = self._source_page(doc_id, pdf_page)
        # Bound a model-facing full page. Internal checks can still inspect the full
        # immutable page, and the result explicitly records any output truncation.
        lines = source["raw_text"].splitlines()
        selected = []
        size = 0
        for line in lines:
            if size + len(line) + 1 > 24000:
                break
            selected.append(line)
            size += len(line) + 1
        result = {**source, "raw_text": "\n".join(selected),
                  "text": "\n".join(f"L{i}: {line}" for i, line in enumerate(selected, 1)),
                  "line_end": len(selected), "total_source_lines": len(lines),
                  "truncated": len(selected) != len(lines)}
        result["evidence_id"] = (f"source:{source['sha256'][:20]}:{doc_id}:p{pdf_page}:"
                                 f"L1-{len(selected)}")
        self.evidence[result["evidence_id"]] = result
        return result

    def _read_context(self, evidence_id, context_lines):
        if not isinstance(evidence_id, str) or not 1 <= len(evidence_id) <= 500:
            raise ValueError("A bounded evidence_id is required")
        if type(context_lines) is not int or not 0 <= context_lines <= 20:
            raise ValueError("context_lines must be an integer 0..20")
        if evidence_id in self.evidence:
            evidence = self.evidence[evidence_id]
        else:
            # Unlike the navigation-only search API, an explicit registered ID is
            # allowed here, still constrained by the task's effective document/date.
            evidence = self.index.read(evidence_id, doc_ids=self.allowed_doc_ids,
                                       available_on=self.available_on)
            if (not evidence.get("ok") or evidence.get("evidence_id") != evidence_id
                    or evidence.get("index_version") != self.index_version):
                raise ValueError("Evidence identifier/version is not registered in this index")
            self._check_document(evidence["doc_id"])
            self.evidence[evidence_id] = evidence
        page = next(page for page in self.catalog._pages(evidence["doc_id"])
                    if page["pdf_page"] == evidence["pdf_page"])
        start = max(1, evidence["line_start"] - context_lines)
        end = min(len(page["text"].splitlines()), evidence["line_end"] + context_lines)
        context = self.catalog.read_fragment(evidence["doc_id"], evidence["pdf_page"],
                                             start_line=start, max_lines=min(80, end - start + 1))
        digest = hashlib.sha256(context["raw_text"].encode("utf-8")).hexdigest()
        context = {**context, "evidence_id": f"context:{self.index_version}:{digest[:20]}:"
                   f"{evidence['doc_id']}:p{evidence['pdf_page']}:L{start}-{context['line_end']}",
                   "index_version": self.index_version,
                   "source_version": evidence.get("source_version") or evidence.get("sha256"),
                   "parent_evidence_id": evidence_id, "requested_line_start": start,
                   "requested_line_end": end, "context_window_truncated": context["line_end"] < end}
        self.evidence[context["evidence_id"]] = context
        # Keep the originally selected fragment separate from the surrounding text;
        # fidelity checks must not silently replace it with a wider quote.
        return {**evidence, "context": context, "context_evidence_id": context["evidence_id"],
                "notice": "原片段与邻接上下文分别保留；上下文行号均属于登记解析页。"}

    def _base_check(self, claim, evidence):
        return {
            "ok": True, "check_id": "check_" + uuid4().hex,
            "claim_id": claim.claim_id, "statement": claim.statement,
            "claim_kind": claim.claim_kind, "status": "needs_human_review",
            "value_period": claim.report_period if claim.claim_kind == "numeric_fact" else None,
            "source_cover_periods": list({
                (item["doc_id"], str(item.get("report_period"))): {
                    "doc_id": item["doc_id"], "source_cover_period": str(item.get("report_period")),
                } for item in evidence
            }.values()),
            "source_versions": sorted({item.get("source_version") or item.get("sha256")
                                       for item in evidence if item.get("source_version")
                                       or item.get("sha256")}),
            "evidence": [dict(item) for item in evidence], "evidence_ids": [
                item["evidence_id"] for item in evidence],
            "check_methods": [], "issue_types": [], "findings": [], "suggestion": "",
            "pending_questions": [], "index_version": self.index_version,
            "claim": claim.model_dump(),
            "judgment_boundary": "结果仅针对列出的实际检查；不是模型自我评价或整个知识库正确性证明。",
        }

    @staticmethod
    def _finish(check, status, issue=None, finding=None, pending=None, suggestion=None):
        check["status"] = status
        if issue and issue not in check["issue_types"]:
            check["issue_types"].append(issue)
        if finding:
            check["findings"].append(finding)
        if pending:
            check["pending_questions"].append(pending)
        if suggestion:
            check["suggestion"] = suggestion
        return check

    def _check_claim(self, claim_id, evidence_ids=None):
        if claim_id not in self.claims:
            raise ValueError("Unknown claim_id")
        claim = self.claims[claim_id]
        identifiers = claim.evidence_ids if evidence_ids is None else evidence_ids
        self._check_evidence(identifiers)
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("Duplicate evidence identifier")
        evidence = [self.evidence[identifier] for identifier in identifiers]
        check = self._base_check(claim, evidence)
        check["submitted_evidence_ids"] = list(claim.evidence_ids)
        check["supplemental_evidence_ids"] = [identifier for identifier in identifiers
                                              if identifier not in claim.evidence_ids]
        missing_original = [identifier for identifier in claim.evidence_ids
                            if identifier not in identifiers or identifier not in self.evidence]
        if missing_original:
            return self._finish(check, "insufficient_evidence", "unsupported_citation",
                                "原提交引用未全部读取并纳入本次核验：" + "；".join(missing_original),
                                "先核对原提交引用；补查证据不能默默替代原引用来宣称整体支持。")
        if claim.claim_kind == "calculation":
            return self._check_calculation(claim, check, evidence)
        check["check_methods"].append("read_evidence_and_source_scope")
        if not evidence:
            return self._finish(check, "insufficient_evidence", "unsupported_citation",
                                "本次任务尚无实际读取的支持证据；不判定说法为事实错误。",
                                "补充对应公司、报告期和指标的原始资料。")
        if (any(not item.get(key) for item in evidence
                for key in ("doc_id", "company", "report_period", "sha256"))
                or any(not item.get("url") and not item.get("is_synthetic") for item in evidence)):
            return self._finish(check, "needs_human_review", "missing_source_metadata",
                                "证据缺少必要来源元信息。", "补齐并核验缺失的来源字段。")
        if any((claim.company is not None and claim.company != item.get("company"))
               or (claim.claim_kind != "numeric_fact" and claim.report_period is not None
                   and claim.report_period != str(item.get("report_period")))
               for item in evidence):
            return self._finish(check, "contradicted", "company_or_period_mismatch",
                                "提交的公司或报告期与引用资料登记信息不匹配。",
                                suggestion="引用与说法公司、报告期一致的资料；当前引用不能支持该说法。")
        if claim.source_version and any(
            claim.source_version != (item.get("source_version") or item.get("sha256"))
            for item in evidence
        ):
            return self._finish(check, "needs_human_review", "missing_source_metadata",
                                "提交版本与实际证据版本不同。", "确认待核验内容来自哪个原始版本。")
        sources = []
        for item in evidence:
            try:
                source = self._source_page(item["doc_id"], item["pdf_page"])
            except (ValueError, OSError, RuntimeError, KeyError) as error:
                return self._finish(check, "needs_human_review", "parse_error",
                                    f"原始资料复读未完成：{error}", "人工检查原始文件及登记哈希。")
            if not source["normalized_text_equal"]:
                return self._finish(check, "needs_human_review", "parse_error",
                                    "登记解析页与原文件重新抽取文本不一致；可能涉及解析或人工校正。",
                                    "人工核对原PDF和校正记录，确定差异是否合理。")
            # Guard against forged or stale quote bodies even if an ID looks valid.
            lines = source["raw_text"].splitlines()
            expected = "\n".join(lines[item["line_start"] - 1:item["line_end"]])
            if _line_content(item["raw_text"]) != _line_content(expected):
                return self._finish(check, "needs_human_review", "parse_error",
                                    "已读片段文字与原文件对应行不一致。", "人工核对证据ID与原文位置。")
            sources.append(source)
        check["check_methods"].append("source_file_sha256_and_layout_reextraction")
        check["source_rechecks"] = [{key: source[key] for key in (
            "doc_id", "pdf_page", "source_version", "extraction_method",
            "source_file_hash_verified", "parsed_page_matches_reextraction",
            "normalized_text_equal", "normalization", "layout_equal", "layout_not_verified",
        )} for source in sources]
        if claim.claim_kind == "fragment_fidelity":
            if any(not source["layout_equal"] for source in sources):
                return self._finish(check, "needs_human_review", "parse_error",
                                    "逐行字符和数值相同，但水平空白或缩进有变化，片段布局完整性需人工检查。",
                                    "核对PDF表头、列位置和版面；不能由空白折叠证明表格关系一致。")
            return self._check_fragment(claim, check, evidence, sources)
        if claim.claim_kind == "numeric_fact":
            return self._check_numeric(claim, check, evidence, sources)
        return self._finish(check, "needs_human_review", None,
                            "原始来源和引用位置已核对，自动工具不能证明解释性说法与原文语义等价。",
                            "人工判断说法是否遗漏限定条件、夸大范围或改变口径。")

    def _check_fragment(self, claim, check, evidence, sources):
        check["check_methods"].append("exact_fragment_and_required_context_comparison")
        if len(evidence) != 1:
            return self._finish(check, "needs_human_review", None,
                                "完整性逐片段检查需要一个明确片段。", "拆分为单片段说法后分别核验。")
        original = evidence[0]["raw_text"]
        submitted = claim.submitted_text if claim.submitted_text is not None else original
        missing = [text for text in claim.required_context if _compact(text) not in _compact(submitted)]
        if missing:
            known = all(_compact(text) in _compact(sources[0]["raw_text"]) for text in missing)
            return self._finish(check, "contradicted" if known else "insufficient_evidence",
                                "context_omission", "待核验片段缺少指定限定条件：" + "；".join(missing),
                                None if known else "确认缺失限定条件是否存在于其他页或资料。",
                                "补充原文中可核实的限定条件，并保留其证据位置。")
        if _normalized(submitted) != _normalized(original):
            issue = "context_omission" if _compact(submitted) in _compact(original) else "parse_error"
            return self._finish(check, "contradicted", issue,
                                "提交片段与指定入库片段不一致（忽略换行和行尾空白差异）。",
                                suggestion="按原文修正候选片段，提交人工审核；不覆盖原始资料。")
        return self._finish(check, "supported", None,
                            "提交片段与登记片段及原文件重新抽取的对应文本一致，指定限定条件未缺失。",
                            suggestion="保留来源版本、页行及表格视觉需人工核验的边界。")

    def _check_numeric(self, claim, check, evidence, sources):
        check["check_methods"].append("unambiguous_single_row_decimal_and_unit_comparison")
        check["checked_fields"] = ["company", "report_period", "source_version", "row_label",
                                   "value", "unit", "required_context"]
        check["unverified_scope"] = [
            "statement自由文字中超出这些结构化字段的解释或判断",
            "原PDF视觉和复杂表格行列关系", "指标口径在原文之外的推断",
        ]
        check["judgment_boundary"] = (
            "supported仅表示列出的结构化字段与原文单行及指定限定条件一致；"
            "不证明statement中额外解释、比较或其他自由语义。"
        )
        if (not claim.row_label or claim.value is None or not claim.unit
                or not claim.company or not claim.report_period):
            return self._finish(check, "needs_human_review", None,
                                "数值核验需要明确的公司、报告期、行标签、提交数值和单位。",
                                "补充这些字段并人工确认指标口径。")
        if claim.unit not in set(AMOUNT_UNITS) | {"%"}:
            return self._finish(check, "needs_human_review", "unit_or_metric_mismatch",
                                "提交单位不在自动核验允许的金额/百分比单位内。",
                                "人工确认单位写法、等价关系和指标口径。")
        observed_context = _compact("\n".join(item["raw_text"] for item in evidence))
        missing_context = [text for text in claim.required_context
                           if _compact(text) not in observed_context]
        if missing_context:
            return self._finish(check, "insufficient_evidence", "context_omission",
                                "已读证据未覆盖指定限定条件：" + "；".join(missing_context),
                                "补读原文上下文，核对限定条件的位置；不能凭数值相同确认口径。")
        rows = []
        for item in evidence:
            lines = item["raw_text"].splitlines()
            for position, line in enumerate(lines):
                if _compact(claim.row_label) not in _compact(line):
                    continue
                if line.strip().startswith(("指标口径", "说明", "标题", "报告期", "表格单位",
                                            "单位", "企业", "模拟", "【")):
                    continue
                values = _NUMBER.findall(line)
                # Embedded digits in a row label (e.g. 2024) are not data cells.
                label_values = _NUMBER.findall(claim.row_label)
                for value in label_values:
                    if value in values:
                        values.remove(value)
                # Match the row label, rather than a prose mention or a different
                # derived metric that happens to contain that label as a substring.
                prefix = line[:line.find(values[0])] if values else line.split("|")[0]
                prefix = re.sub(r"[（(](?:人民币)?(?:百万元|亿元|万元|千元|元|%|％)[）)]", "", prefix)
                prefix = _compact(prefix).strip("|：:")
                label = _compact(claim.row_label).strip("|：:")
                if prefix not in {label, "本期" + label, "当期" + label}:
                    continue
                if len(values) != 1:
                    rows.append({"ambiguous": True, "line": line, "missing_value": not values})
                    continue
                if not re.fullmatch(r"[-+]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", values[0]):
                    rows.append({"ambiguous": True, "line": line, "malformed_numeric_text": True})
                    continue
                units = set(_UNIT.findall(line))
                # Unit headers must precede the actual row and be nearby. A unit
                # from another distant table cannot validate a value by coincidence.
                if not units:
                    for header in reversed(lines[max(0, position - 15):position]):
                        if "单位" in header and len(header) <= 150:
                            units = set(_UNIT.findall(header))
                            break
                units = {"%" if unit == "％" else unit for unit in units}
                rows.append({"ambiguous": len(units) != 1, "line": line,
                             "value": values[0].replace(",", ""),
                             "unit": next(iter(units)) if len(units) == 1 else None,
                             "evidence_id": item["evidence_id"],
                             "doc_id": item["doc_id"], "pdf_page": item["pdf_page"],
                             "line_number": item["line_start"] + position})
        # Overlapping reads of exactly the same row should not create ambiguity.
        unique = {(row.get("doc_id"), row.get("pdf_page"), row.get("line_number"),
                   row.get("value"), row.get("unit"), row["line"]) for row in rows}
        if not rows:
            return self._finish(check, "insufficient_evidence", "unsupported_citation",
                                "引用原文中未找到提交指标的明确数据行；这不是事实错误证明。",
                                "补充直接支持该指标的证据。")
        if all(row.get("missing_value") for row in rows):
            return self._finish(check, "insufficient_evidence", "unsupported_citation",
                                "原文指标行没有可读取的明确数值；未披露不等于零。",
                                "补充指标金额的原始披露或提交人工核实。")
        contributing = {row.get("evidence_id") for row in rows if not row.get("ambiguous")}
        unsupported_original = [identifier for identifier in claim.evidence_ids
                                if identifier not in contributing]
        if unsupported_original and any(row.get("evidence_id") in contributing for row in rows):
            return self._finish(check, "needs_human_review", "unsupported_citation",
                                "补查证据包含候选数据行，但原提交引用未逐条直接支持该指标："
                                + "；".join(unsupported_original),
                                "人工核对原引用与候选替代引用；不自动发布修订后的引用。")
        if len(unique) != 1 or any(row["ambiguous"] for row in rows):
            return self._finish(check, "needs_human_review", None,
                                "表行包含多个数值、单位不清或出现多条不同数据，不能自动确定行列关系。",
                                "人工核对表头、年份列、单位和指标口径。")
        row = rows[0]
        source = next(item for item in sources
                      if item["doc_id"] == row["doc_id"] and item["pdf_page"] == row["pdf_page"])
        period_result = self._check_row_period(claim, check, row, source)
        if period_result is not None:
            return period_result
        check["observed_value"] = row["value"]
        check["observed_unit"] = row["unit"]
        check["observed_row"] = row
        if row["unit"] != claim.unit:
            return self._finish(check, "contradicted", "unit_or_metric_mismatch",
                                f"提交单位为{claim.unit}，原文明确单位为{row['unit']}。",
                                suggestion="按原文标明单位；若需换算，另调用确定性单位换算并保留计算记录。")
        if number(row["value"]) != number(claim.value):
            return self._finish(check, "contradicted", "unsupported_citation",
                                f"提交数值{claim.value}与原文单行数值{row['value']}不同。",
                                suggestion="候选更正为原文所载数值，并人工确认指标名称和口径。")
        return self._finish(check, "supported", None,
                            "来源范围、原文件哈希和对应文本一致；指定单行指标数值及单位吻合。",
                            suggestion="保留实际证据位置；本结果不证明其他行列或解释判断正确。")

    def _check_row_period(self, claim, check, row, source):
        """Bind a value to an explicit source heading, never merely its catalog year."""
        check["check_methods"].append("nearest_explicit_source_period_heading")
        lines = source["raw_text"].splitlines()
        candidates = []
        for position, line in enumerate(lines[:row["line_number"]]):
            compact = _compact(line)
            years = set(re.findall(r"(?<!\d)(20\d{2})(?!\d)", compact))
            if not years or len(compact) > 160:
                continue
            explicit = ("报告期" in compact or "年度" in compact
                        or re.fullmatch(r"[|\d年./\-]+", compact))
            if explicit:
                candidates.append((position, line, years))
        if not candidates or not re.fullmatch(r"20\d{2}", claim.report_period or ""):
            return self._finish(check, "needs_human_review", "company_or_period_mismatch",
                                "数据行附近没有可确认的年度表头，或提交期次超出年度自动核验范围。",
                                "人工确认值所属报告期；年报目录年份不能代替表内年度。")
        position, text, years = candidates[-1]
        # Several consecutive one-year column labels still describe a multi-year
        # table. A report title followed by a specific table heading is different:
        # the nearer table heading controls the row's period.
        if re.fullmatch(r"[|\d年./\-]+", _compact(text)):
            for earlier_position, earlier_text, earlier_years in reversed(candidates[:-1]):
                if (position - earlier_position <= 3
                        and re.fullmatch(r"[|\d年./\-]+", _compact(earlier_text))):
                    years |= earlier_years
                else:
                    break
        quote_id = (f"source-period:{source['source_version'][:20]}:{row['doc_id']}:"
                    f"p{row['pdf_page']}:L{position + 1}")
        quote = {**source, "evidence_id": quote_id, "raw_text": text,
                 "text": f"L{position + 1}: {text}", "line_start": position + 1,
                 "line_end": position + 1, "notice": "原文件重新抽取的年度表头；用于数据期次绑定。"}
        self.evidence[quote_id] = quote
        if quote_id not in check["evidence_ids"]:
            check["evidence"].append(quote)
            check["evidence_ids"].append(quote_id)
        check["period_binding"] = {"years": sorted(years), "heading": text,
                                   "evidence_id": quote_id, "catalog_year_alone_not_proof": True}
        if len(years) != 1:
            return self._finish(check, "needs_human_review", "company_or_period_mismatch",
                                "相邻表头含多个年度，不能由单个数值自动识别年份列。",
                                "人工核对年度列与数值的对应关系。")
        if next(iter(years)) != claim.report_period:
            return self._finish(check, "contradicted", "company_or_period_mismatch",
                                f"原文就近表头标明{next(iter(years))}年度，与提交{claim.report_period}不一致。",
                                suggestion="候选修订应采用该表明确标明的年度，或另找提交年度的证据。")
        return None

    def _check_calculation(self, claim, check, evidence):
        check["check_methods"].append("whitelisted_decimal_calculation")
        check["checked_fields"] = ["calculation.operation", "calculation.operands",
                                   "calculation.unit", "calculation.decimal_places",
                                   "calculation.expected_value", "calculation.expected_unit"]
        check["unverified_scope"] = ["原文件和来源元信息", "公司和报告期",
                                   "操作数的财务含义及实际原文支持", "财务指标同口径同单位前提"]
        check["judgment_boundary"] = "仅执行提交的限定算术程序；不声称核验了来源、公司、报告期或操作数业务含义。"
        if claim.calculation is None:
            return self._finish(check, "insufficient_evidence", "calculation_error",
                                "没有提供可执行的限定计算程序。", "提供操作、输入单位、操作数和预期结果。")
        program = claim.calculation
        result = deterministic_calculate(program.operation, program.operands, program.unit,
                                         program.decimal_places)
        calculation = {"ok": True, **result, "operation": program.operation,
                       "operands": program.operands, "evidence_ids": check["evidence_ids"],
                       "calculation_id": "calc_" + uuid4().hex,
                       "scope": "arithmetic_only_inputs_not_automatically_source_verified"}
        self.calculations[calculation["calculation_id"]] = calculation
        self.store.record_event(self.task_id, self.session_id, "calculation", "check_claim",
                                arguments=program.model_dump(), result=calculation,
                                evidence=calculation["evidence_ids"])
        check["calculation"] = calculation
        if (number(result["result"]) != number(program.expected_value)
                or result["unit"] != program.expected_unit):
            return self._finish(check, "contradicted", "calculation_error",
                                "提交计算结果或结果单位与确定性执行结果不同。",
                                suggestion=f"候选计算结果为{result['result']} {result['unit']}；另核验操作数的来源与口径。")
        return self._finish(check, "needs_human_review", None,
                            "算术结果一致；操作数是否代表所声称的财务指标尚未由该计算自动证明。",
                            "逐个核验操作数、同口径和同单位前提后再确认业务结论。")

    def _save_record(self, claim_id, check_ids, suggestion="", pending_questions=None):
        if claim_id not in self.claims:
            raise ValueError("Unknown claim_id")
        if (not isinstance(check_ids, list) or not 1 <= len(check_ids) <= 10
                or len(set(check_ids)) != len(check_ids)
                or any(identifier not in self.checks for identifier in check_ids)):
            raise ValueError("check_ids must reference 1..10 actual checks in this task")
        checks = [self.checks[identifier] for identifier in check_ids]
        if any(check["claim_id"] != claim_id for check in checks):
            raise ValueError("Check belongs to another claim")
        if not isinstance(suggestion, str) or len(suggestion) > 3000:
            raise ValueError("Candidate suggestion must be bounded text")
        pending_questions = pending_questions or []
        if (not isinstance(pending_questions, list) or len(pending_questions) > 20
                or any(not isinstance(item, str) or not item.strip() or len(item) > 1000
                       for item in pending_questions)):
            raise ValueError("pending_questions must be at most 20 bounded strings")
        statuses = {check["status"] for check in checks}
        status = next(iter(statuses)) if len(statuses) == 1 else "needs_human_review"
        actual_evidence = {item["evidence_id"]: item for check in checks for item in check["evidence"]}
        record = {
            "task_id": self.task_id, "session_id": self.session_id, "claim_id": claim_id,
            "statement": self.claims[claim_id].statement,
            "claim": self.claims[claim_id].model_dump(), "status": status,
            "value_period": self.claims[claim_id].report_period
            if self.claims[claim_id].claim_kind == "numeric_fact" else None,
            "source_cover_periods": list({
                (item["doc_id"], str(item.get("report_period"))): {
                    "doc_id": item["doc_id"], "source_cover_period": str(item.get("report_period")),
                } for item in actual_evidence.values()
            }.values()),
            "source_versions": sorted({version for check in checks
                                       for version in check["source_versions"]}),
            "evidence": list(actual_evidence.values()), "check_ids": check_ids,
            "check_methods": list(dict.fromkeys(method for check in checks
                                                for method in check["check_methods"])),
            "issue_types": list(dict.fromkeys(issue for check in checks for issue in check["issue_types"])),
            "checks": checks,
            "checked_fields": list(dict.fromkeys(field for check in checks
                                                 for field in check.get("checked_fields", []))),
            "unverified_scope": list(dict.fromkeys(boundary for check in checks
                                                   for boundary in check.get("unverified_scope", []))),
            "judgment_boundary": "；".join(dict.fromkeys(check["judgment_boundary"] for check in checks)),
            "suggestion": suggestion or "；".join(dict.fromkeys(
                check["suggestion"] for check in checks if check["suggestion"])),
            "suggestion_kind": "candidate_not_approved",
            "pending_questions": list(dict.fromkeys(pending_questions + [
                question for check in checks for question in check["pending_questions"]
            ])), "publication_status": "candidate_only", "index_version": self.index_version,
        }
        if len(statuses) > 1:
            record["pending_questions"].append("多次实际检查结果不一致，需人工复核；未自动覆盖旧结论。")
        # Apply the audit store's explicitly registered-secret redaction as well as
        # environment redaction before candidate storage or model-facing output.
        import json
        record = json.loads(self.store._json(record))
        saved = self.verification_store.append(record)
        self.saved_records[saved["record_id"]] = saved
        return {"ok": True, **saved}

    def dispatch(self, name, args):
        if name not in _NEW_TOOLS:
            return super().dispatch(name, args)
        try:
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object")
            self.index.assert_current()
            if name == "read_source_page":
                if set(args) != {"doc_id", "pdf_page"}:
                    raise ValueError("read_source_page requires doc_id and pdf_page")
                result = self._read_source_page(**args)
            elif name == "read_evidence_context":
                if set(args) - {"evidence_id", "context_lines"} or "evidence_id" not in args:
                    raise ValueError("read_evidence_context requires evidence_id, optional context_lines")
                result = self._read_context(args["evidence_id"], args.get("context_lines", 8))
            elif name == "check_claim":
                if set(args) - {"claim_id", "evidence_ids"} or "claim_id" not in args:
                    raise ValueError("check_claim requires claim_id and optional evidence_ids")
                result = self._check_claim(args["claim_id"], args.get("evidence_ids"))
                self.checks[result["check_id"]] = result
            else:
                if set(args) - {"claim_id", "check_ids", "suggestion", "pending_questions"}:
                    raise ValueError("Unexpected candidate save argument")
                result = self._save_record(**args)
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, DecimalException) as error:
            result = {"ok": False, "error": {"code": "invalid_verification_input", "message": str(error)}}
        event = self.store.record_event(
            self.task_id, self.session_id, "tool", name, arguments=args, result=result,
            evidence=result if name in {"read_source_page", "read_evidence_context"}
            and result.get("ok") else None, error=result.get("error"),
        )
        result["event_id"] = event
        return result

    def as_langchain_tools(self):
        from langchain_core.tools import tool

        @tool
        def read_source_page(doc_id: str, pdf_page: int) -> dict:
            """重新读取登记原始PDF页或明确模拟txt，核对SHA256；文本一致仍不能证明表格视觉正确。"""
            return self.dispatch("read_source_page", {"doc_id": doc_id, "pdf_page": pdf_page})

        @tool
        def read_evidence_context(evidence_id: str, context_lines: int = 8) -> dict:
            """读取已登记证据ID的原片段及邻接原文，保留原片段和上下文各自页行；限本任务资料范围。"""
            return self.dispatch("read_evidence_context", {"evidence_id": evidence_id,
                                                          "context_lines": context_lines})

        @tool
        def check_claim(claim_id: str, evidence_ids: list[str] | None = None) -> dict:
            """对已实际读取的证据执行保守核验，返回check_id；查不到证据不判事实错误，复杂口径交人审。"""
            return self.dispatch("check_claim", {"claim_id": claim_id, "evidence_ids": evidence_ids})

        @tool
        def save_verification_record(claim_id: str, check_ids: list[str], suggestion: str = "",
                                     pending_questions: list[str] | None = None) -> dict:
            """仅保存实际检查产生的不可变候选记录，返回record_id；不覆盖原资料、不发布正式长期记忆。"""
            return self.dispatch("save_verification_record", {
                "claim_id": claim_id, "check_ids": check_ids, "suggestion": suggestion,
                "pending_questions": pending_questions,
            })

        return super().as_langchain_tools() + [read_source_page, read_evidence_context,
                                               check_claim, save_verification_record]
