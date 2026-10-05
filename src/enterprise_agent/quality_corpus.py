"""Read-only corpus quality checks and traceability sidecars, never a new index."""

from __future__ import annotations

import hashlib
import io
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.catalog import DataCatalog


def text_sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalized_lines(text):
    """Preserve rows and numeric boundaries; collapse horizontal padding only."""
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip()
                     for line in text.replace("\r\n", "\n").splitlines()).strip()


def risk(code, message, kind="heuristic_pending_review", **details):
    if kind not in {"observed", "heuristic_pending_review", "simulated_error"}:
        raise ValueError("Unknown quality finding kind")
    return {"code": code, "kind": kind, "message": message, **details}


def read_registered_source_page(root, doc_id, pdf_page, catalog=None):
    """Hash immutable registered bytes and reextract one page, without corpus writes."""
    root = Path(root).resolve()
    catalog = catalog or DataCatalog(root)
    document = catalog._documents.get(doc_id)
    if not document:
        raise ValueError("Unknown document")
    if type(pdf_page) is not int or pdf_page < 1:
        raise ValueError("A positive PDF/logical page is required")
    relative = document.get("pdf_path") or document.get("raw_path")
    if not relative:
        raise ValueError("No registered original source")
    path = (root / relative).resolve()
    if not path.is_relative_to(root / "data" / "raw"):
        raise ValueError("Original source must stay within data/raw")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != document.get("sha256"):
        raise ValueError("Original source hash differs from registration")
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        if pdf_page > len(reader.pages):
            raise ValueError("PDF page does not exist")
        text = reader.pages[pdf_page - 1].extract_text(extraction_mode="layout") or ""
        method = "pypdf_layout_reextraction"
    elif path.suffix.lower() == ".txt" and document.get("is_synthetic"):
        if pdf_page != 1:
            raise ValueError("Fictional fixture has one logical page")
        text = raw.decode("utf-8-sig")
        method = "explicit_synthetic_utf8_text"
    else:
        raise ValueError("Only registered PDF or explicitly synthetic text is supported")
    return {"doc_id": doc_id, "pdf_page": pdf_page, "raw_text": text,
            "source_version": digest, "sha256": digest, "source_hash_verified": True,
            "extraction_method": method, "is_synthetic": bool(document.get("is_synthetic")),
            "source_path": relative, "url": document.get("url"),
            "layout_not_verified": True,
            "notice": "重新抽取文本不证明PDF视觉、表格单元格及跨页行列关系可靠。"}


class CorpusQualityAuditor:
    def __init__(self, root, index=None):
        self.root = Path(root).resolve()
        self.catalog = DataCatalog(self.root)
        if index is None:
            from enterprise_agent.retrieval import EvidenceIndex
            index = EvidenceIndex(self.root)
        self.index = index
        self.index.assert_current()
        self.lookup = {chunk["evidence_id"]: chunk for chunk in index.chunks}
        self._source_cache = {}

    def _page(self, doc_id, pdf_page):
        page = next((item for item in self.catalog._pages(doc_id)
                     if item["pdf_page"] == pdf_page), None)
        if page is None:
            raise ValueError("Parsed source page not found")
        return page

    @staticmethod
    def _reference(doc_id, pdf_page, line_number, text, within_fragment):
        return {"doc_id": doc_id, "pdf_page": pdf_page, "line_start": line_number,
                "line_end": line_number, "raw_text": text,
                "within_fragment": within_fragment,
                "binding_status": "candidate_context_not_verified_cell_relation"}

    def trace_chunk(self, chunk):
        document = self.catalog._documents.get(chunk.get("doc_id"))
        findings = []
        if not document:
            return {"evidence_id": chunk.get("evidence_id"), "risks": [risk(
                "unknown_source_document", "片段引用未登记文档", "observed")],
                "fragment_matches_parsed_span": False, "metadata_matches_registration": False}
        page = self._page(chunk["doc_id"], chunk["pdf_page"])
        lines = page["text"].splitlines()
        start, end = chunk["line_start"], chunk["line_end"]
        valid = type(start) is int and type(end) is int and 1 <= start <= end <= len(lines)
        same = valid and chunk.get("raw_text") == "\n".join(lines[start - 1:end])
        if not same:
            findings.append(risk("fragment_text_or_bounds_mismatch", "入库片段与登记页行不一致", "observed"))
        matched_metadata = all(chunk.get(name) == document.get(name)
                               for name in ("company", "report_period", "publication_date", "sha256"))
        matched_metadata = matched_metadata and chunk.get("source_version") == document.get("sha256")
        if not matched_metadata:
            findings.append(risk("fragment_source_metadata_mismatch", "片段元信息与来源登记不一致", "observed"))
        if chunk.get("raw_text_sha256") != text_sha256(chunk.get("raw_text", "")):
            findings.append(risk("fragment_body_hash_mismatch", "片段文字哈希不同", "observed"))
        if page.get("printed_page") is None and not document.get("is_synthetic"):
            findings.append(risk("printed_page_not_confirmed", "印刷页码缺失，保留PDF页定位；待人工核对"))
        if "unreviewed" in page.get("parse_status", ""):
            findings.append(risk("content_review_pending", "登记解析状态仍为未复核，不等于内容已经正确"))
        unit_headers, contexts = [], []
        near_start, near_end = max(0, start - 41), min(len(lines), end + 20)
        for position in range(near_start, near_end):
            line = lines[position]
            within = start <= position + 1 <= end
            if re.search(r"(?:表格)?单位\s*[:：]", line):
                unit_headers.append(self._reference(chunk["doc_id"], chunk["pdf_page"],
                                                    position + 1, line, within))
            if re.search(r"合并范围|母公司|费用化|资本化|不含|包括|仅限|调整后|重述", line):
                contexts.append(self._reference(chunk["doc_id"], chunk["pdf_page"],
                                                position + 1, line, within))
        unit_headers = sorted(unit_headers, key=lambda item: abs(item["line_start"] - start))[:8]
        contexts = sorted(contexts, key=lambda item: abs(item["line_start"] - start))[:8]
        if unit_headers and not any(item["within_fragment"] for item in unit_headers):
            findings.append(risk("unit_header_outside_fragment", "近邻单位表头不在片段内；只能作为补读线索，不能自动绑定单位"))
        if contexts and any(not item["within_fragment"] for item in contexts):
            findings.append(risk("qualifier_outside_fragment", "近邻限定条件位于片段外，需人工确认其是否适用"))
        row_hints = sum(bool(re.search(r"\S\s{2,}\S", line) and re.search(r"\d", line))
                        for line in chunk.get("raw_text", "").splitlines())
        if (chunk.get("table_layout_status") == "oversized_table_may_be_split" or row_hints >= 2
                or re.search(r"单位\s*[:：]", chunk.get("raw_text", ""))):
            findings.append(risk("table_cells_not_validated", "保留了原文布局，但尚无可靠单元格及跨页表关系核验"))
        return {"evidence_id": chunk["evidence_id"], "doc_id": chunk["doc_id"],
                "index_version": self.index.index_version, "source_version": chunk.get("source_version"),
                "company": chunk.get("company"), "report_period": chunk.get("report_period"),
                "publication_date": chunk.get("publication_date"), "url": chunk.get("url"),
                "is_synthetic": bool(document.get("is_synthetic")),
                "original_location": {"pdf_page": chunk["pdf_page"], "printed_page": page.get("printed_page"),
                                      "line_start": start, "line_end": end},
                "fragment_matches_parsed_span": same, "metadata_matches_registration": matched_metadata,
                "unit_headers": unit_headers, "context_refs": contexts, "risks": findings,
                "content_review_status": "pending", "sidecar_role": "read_only_navigation_not_agent_memory"}

    def compare_evidence(self, evidence_id, context_lines=8, reextract=True):
        self.index.assert_current()
        if type(context_lines) is not int or not 0 <= context_lines <= 20:
            raise ValueError("context_lines must be 0..20")
        if evidence_id not in self.lookup:
            raise ValueError("Unknown registered evidence identifier")
        chunk = self.lookup[evidence_id]
        trace = self.trace_chunk(chunk)
        page = self._page(chunk["doc_id"], chunk["pdf_page"])
        lines = page["text"].splitlines()
        start = max(1, chunk["line_start"] - context_lines)
        end = min(len(lines), chunk["line_end"] + context_lines)
        parsed = {"doc_id": chunk["doc_id"], "pdf_page": chunk["pdf_page"],
                  "line_start": start, "line_end": end,
                  "raw_text": "\n".join(lines[start - 1:end]),
                  "printed_page": page.get("printed_page"), "parse_status": page.get("parse_status")}
        source_excerpt = None
        binding = {"metadata_equal": trace["metadata_matches_registration"],
                   "text_equal": trace["fragment_matches_parsed_span"],
                   "normalized_text_equal": None, "layout_equal": None,
                   "nonwhitespace_characters_equal": None, "layout_not_verified": True}
        findings = list(trace["risks"])
        if reextract:
            try:
                # Read immutable original bytes each time, rather than hiding drift
                # behind a source-page cache from a previous UI request.
                source = read_registered_source_page(self.root, chunk["doc_id"], chunk["pdf_page"], self.catalog)
                source_lines = source["raw_text"].splitlines()
                source_excerpt = {**source, "line_start": start,
                                  "line_end": min(end, len(source_lines)),
                                  "raw_text": "\n".join(source_lines[start - 1:end]),
                                  "line_coordinates": "reextracted_source_lines_not_reliable_pdf_cells"}
                binding.update(normalized_text_equal=normalized_lines(page["text"]) == normalized_lines(source["raw_text"]),
                               layout_equal=page["text"] == source["raw_text"],
                               nonwhitespace_characters_equal="".join(page["text"].split()) == "".join(source["raw_text"].split()),
                               normalization="linewise_horizontal_padding_to_single_space_preserve_lines_and_tokens")
                if not binding["nonwhitespace_characters_equal"]:
                    findings.append(risk("source_reextraction_content_difference",
                                         "重新抽取与登记页文字不同；可能解析或校正，需人工核对", "observed"))
                elif not binding["normalized_text_equal"]:
                    findings.append(risk("source_token_spacing_difference",
                                         "除空白外字符顺序一致，但词间或标点空白改变；严格文本比较不等价，不能自动忽略数字分隔", "observed"))
                elif not binding["layout_equal"]:
                    findings.append(risk("source_horizontal_spacing_difference",
                                         "逐行文字相同但水平空白有变化；不能证明表格行列视觉一致", "observed"))
            except (ValueError, OSError, RuntimeError, KeyError) as error:
                findings.append(risk("original_source_read_failed", str(error), "observed"))
                binding["source_read_error"] = str(error)
        return {"evidence_id": evidence_id, "fragment": self.index.read(evidence_id),
                "parsed_page_excerpt": parsed, "original_source_excerpt": source_excerpt,
                "binding": binding, "unit_headers": trace["unit_headers"], "context_refs": trace["context_refs"],
                "risks": findings, "content_review_status": "pending",
                "review_boundary": "源文件/行位可核验不等于财务口径、表格语义或答案正确。"}

    def default_dev_locations(self):
        selected = []
        # Source-text navigation on the existing development companies only.
        # No annotations or standard answers are opened by this audit module.
        for doc_id in ("haier_2023", "haier_2024"):
            if doc_id not in self.catalog._documents:
                continue
            for page in self.catalog._pages(doc_id):
                compact = "".join(page["text"].split())
                if "研发投入合计" in compact or "研发投入总额占营业收入" in compact:
                    selected.append((doc_id, page["pdf_page"]))
        return list(dict.fromkeys(selected))[:12]

    def audit(self, sample_locations=None):
        self.index.assert_current()
        documents = []
        findings = []
        for doc_id, document in self.catalog._documents.items():
            required = ["doc_id", "company", "report_period", "publication_date", "sha256", "pages_path"]
            if not document.get("is_synthetic"):
                required.append("url")
            missing = [field for field in required if not document.get(field)]
            relative = document.get("pdf_path") or document.get("raw_path")
            source_ok, digest, error = False, None, None
            try:
                if not relative:
                    raise ValueError("No original source path")
                path = (self.root / relative).resolve()
                if not path.is_relative_to(self.root / "data" / "raw"):
                    raise ValueError("Source outside data/raw")
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                source_ok = digest == document.get("sha256")
                if not source_ok:
                    error = "Source hash mismatch"
            except (OSError, ValueError) as exception:
                error = str(exception)
            if missing:
                findings.append(risk("missing_source_metadata", "来源必需字段缺失", "observed", doc_id=doc_id, fields=missing))
            if error:
                findings.append(risk("source_file_verification_failed", error, "observed", doc_id=doc_id))
            statuses = Counter(page.get("parse_status", "unknown") for page in self.catalog._pages(doc_id))
            documents.append({"doc_id": doc_id, "company": document.get("company"),
                              "report_period": document.get("report_period"), "publication_date": document.get("publication_date"),
                              "sha256": document.get("sha256"), "actual_sha256": digest,
                              "source_file_hash_verified": source_ok, "missing_metadata": missing,
                              "url": document.get("url"), "is_synthetic": bool(document.get("is_synthetic")),
                              "parse_status_counts": dict(statuses), "content_review_status": "pending",
                              "registration_does_not_prove_content": True})
        traces = [self.trace_chunk(chunk) for chunk in self.index.chunks]
        counts = Counter(item["code"] for trace in traces for item in trace["risks"])
        duplicates = [identifier for identifier, count in Counter(chunk["evidence_id"] for chunk in self.index.chunks).items() if count > 1]
        if duplicates:
            findings.append(risk("duplicate_evidence_identifier", "证据ID重复", "observed", evidence_ids=duplicates))
        sample_checks = []
        locations = self.default_dev_locations() if sample_locations is None else sample_locations
        if len(locations) > 40:
            raise ValueError("At most 40 source-page audit samples")
        for doc_id, page in dict.fromkeys(tuple(location) for location in locations):
            chunk = next((item for item in self.index.chunks if item["doc_id"] == doc_id and item["pdf_page"] == page), None)
            if chunk:
                sample_checks.append(self.compare_evidence(chunk["evidence_id"]))
        manifest = getattr(self.index, "manifest", {})
        report = {
            "schema_version": 1, "audit_id": "audit_" + text_sha256(json.dumps({
                "index": self.index.index_version, "documents": documents, "counts": dict(counts),
            }, ensure_ascii=False, sort_keys=True))[:20],
            "created_at": datetime.now(timezone.utc).isoformat(), "index_version": self.index.index_version,
            "documents": documents, "source_documents": len(documents), "chunks": len(traces),
            "source_hash_verified_count": sum(document["source_file_hash_verified"] for document in documents),
            "fragment_span_equal_count": sum(trace["fragment_matches_parsed_span"] for trace in traces),
            "metadata_equal_count": sum(trace["metadata_matches_registration"] for trace in traces),
            "risk_counts": dict(counts), "findings": findings, "source_page_checks": sample_checks,
            "sample_selection": "existing_development_company_source_navigation_no_gold_labels",
            "embedding_truncated_chunks": manifest.get("embedding_truncated_chunks"),
            "review_boundary": "全部片段对登记解析页检查；原PDF只复读列出的样本页。启发式风险不是已证实错误。",
            "corpus_modified": False, "index_modified": False, "long_term_memory_published": False,
        }
        return report, traces


def save_quality_audit(root, output_dir=None, sample_locations=None):
    root = Path(root).resolve()
    destination = Path(output_dir) if output_dir else root / "artifacts" / "rag_quality" / "qa-v1"
    destination = destination.resolve()
    if not destination.is_relative_to(root / "artifacts" / "rag_quality"):
        raise ValueError("Quality audit outputs must remain under artifacts/rag_quality")
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("corpus_audit.json", "traceability.jsonl"):
        if (destination / name).exists():
            raise FileExistsError("Existing audit results are immutable; choose another new run directory")
    report, traces = CorpusQualityAuditor(root).audit(sample_locations)
    trace_text = "\n".join(json.dumps(trace, ensure_ascii=False) for trace in traces) + "\n"
    (destination / "traceability.jsonl").write_text(trace_text, encoding="utf-8", newline="\n")
    report["traceability_sha256"] = text_sha256(trace_text)
    report["traceability_file"] = str((destination / "traceability.jsonl").relative_to(root))
    (destination / "corpus_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return report


def save_source_comparison_followup(root, output_dir=None, sample_locations=None):
    """Append a refined source comparison; preserve every earlier audit artifact."""
    root = Path(root).resolve()
    destination = (Path(output_dir) if output_dir else root / "artifacts" / "rag_quality" / "qa-v1").resolve()
    if not destination.is_relative_to(root / "artifacts" / "rag_quality"):
        raise ValueError("Quality outputs must remain under artifacts/rag_quality")
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "source_comparison_followup.json"
    if target.exists():
        raise FileExistsError("Existing followup is immutable")
    auditor = CorpusQualityAuditor(root)
    comparisons = []
    for doc_id, page in sample_locations or auditor.default_dev_locations():
        chunk = next(item for item in auditor.index.chunks
                     if item["doc_id"] == doc_id and item["pdf_page"] == page)
        comparisons.append(auditor.compare_evidence(chunk["evidence_id"]))
    report = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
              "index_version": auditor.index.index_version, "source_page_checks": comparisons,
              "reason": "细分空白差异与非空白字符差异；此前严格比较结果和审计文件全部保留。",
              "boundary": "非空白字符一致仅是诊断信息，不用来合并数字token，也不证明表格布局可靠。",
              "original_audit_retained": True, "corpus_modified": False, "index_modified": False}
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return report
