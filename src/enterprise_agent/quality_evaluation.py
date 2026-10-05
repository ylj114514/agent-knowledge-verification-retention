"""Evaluator-only RAG acceptance; public artifacts contain no answer/evidence labels.

This module is intentionally not imported by Agent tools or the page. It reads
labels after a split gate, scores observable SQLite runs, and publishes a narrow
projection for the page. Historical test data is a fixed regression, not unseen.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from enterprise_agent.tools import AMOUNT_UNITS, deterministic_calculate

MODES = ("bm25", "bge", "rrf")
CAPABILITIES = ("number", "unit", "value_period", "metric_scope", "calculation",
                "citation", "abstention")
PUBLIC_SCHEMA = "rag-quality-public-v1"
OUTPUT_RELATIVE = Path("artifacts/rag_quality/qa-v1")
REVIEW_STATUS = "assistant_source_checked; independent_human_review_pending"
DENOMINATOR = (
    "Recall完整/重叠分母是可回答题的已标支持区间数；完整要求前k结果原文行区间并集覆盖整个区间，"
    "重叠只要求同文档同页至少一行交集。全部证据覆盖率分母是可回答题数。不可回答题不进入正证据分母。"
    "题均值与事实组均值分别统计，同组改写不是独立样本。真实/模拟分开。"
    "支持区间并非穷尽所有相关原文，不据未标片段计算Precision或判错。"
)
LIMITATIONS = [
    "标注仍待独立人工复核，自动检查不构成人工审定。",
    "数值、单位、声明年份、工具算式及实际引用位置分别检查；复杂表头、重述口径和自由解释仍待人工复核。",
    "检索覆盖不等于Agent正确；模型解释、候选建议和自评分不作为评测标准。",
    "历史test已经运行过；授权后再次使用仅是固定回归，不是新独立未见测试。",
    "未实际运行的题明确not_run；合同注入和工具演示不计入live Agent指标。",
    "按最新一次实际匹配运行统计单题能力，所有历史失败和重试另列；不把重复尝试当独立事实。",
]


def _now():
    return datetime.now(timezone.utc).isoformat()


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _normal_text(value):
    return re.sub(r"[\s，。！？、,!?：:；;（）()]+", "", str(value))


def public_queries(root, split):
    """Read only the public question export; refuse accidental label columns."""
    if split not in {"train", "dev", "test"}:
        raise ValueError("Unknown split")
    path = Path(root) / f"data/evaluation/questions_{split}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if any(set(row) != {"id", "question", "doc_ids"} for row in rows):
        raise ValueError("Public query export must contain only id/question/doc_ids")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate public question id")
    return rows


def _require_test_freeze(root, index=None, allow_historical_test=False):
    # This gate runs before opening the combined annotation file.
    if not allow_historical_test:
        raise ValueError("Final test requires explicit authorization; historical test is regression")
    path = Path(root) / OUTPUT_RELATIVE / "freeze.evaluation-only.json"
    if not path.exists():
        raise ValueError("Freeze the quality plan on dev before historical test regression")
    freeze = json.loads(path.read_text(encoding="utf-8"))
    current = quality_fingerprint(root, index)
    if freeze["fingerprint"] != current:
        raise ValueError("Quality plan/index/config/prompt differs from the dev freeze")
    return freeze


def load_annotations(root, split, *, index=None, allow_historical_test=False):
    if split == "test":
        _require_test_freeze(root, index, allow_historical_test)
    elif split not in {"train", "dev"}:
        raise ValueError("Unknown annotation split")
    rows = []
    # Legacy labels share one file. Discard non-requested lines before JSON
    # parsing; test answer fields are not inspected during dev. Separate files
    # can be supplied later without changing the public query interface.
    path = Path(root) / f"data/evaluation/annotations_{split}.jsonl"
    separate = path.exists()
    if not separate:
        path = Path(root) / "data/evaluation/annotations.jsonl"
    split_pattern = re.compile(r'"split"\s*:\s*"' + re.escape(split) + r'"')
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip() and (separate or split_pattern.search(line)):
                row = json.loads(line)
                if row["split"] != split:
                    raise ValueError("Separate annotation file contains another split")
                rows.append(row)
    public = {row["id"]: row for row in public_queries(root, split)}
    if len({row["id"] for row in rows}) != len(rows) or set(public) != {row["id"] for row in rows}:
        raise ValueError("Annotation ids and public question ids differ")
    if any(row["question"] != public[row["id"]]["question"] or
           row["doc_ids"] != public[row["id"]]["doc_ids"] for row in rows):
        raise ValueError("Label task input differs from public task input")
    return rows


def audit_splits(root, annotations=None, *, full_labels=None):
    """Public grouping audit works before any test labels are authorized."""
    registry = json.loads((Path(root) / "data/evaluation/splits.json").read_text(encoding="utf-8"))
    ids, group_splits, question_splits, documents = {}, defaultdict(set), defaultdict(set), defaultdict(set)
    issues = []
    groups = registry.get("groups", {})
    for split in ("train", "dev", "test"):
        queries = public_queries(root, split)
        if set(registry.get("ids", {}).get(split, [])) != {row["id"] for row in queries}:
            issues.append({"type": "registry_public_id_mismatch", "split": split})
        for row in queries:
            if row["id"] in ids:
                issues.append({"type": "question_id_cross_split", "id": row["id"]})
            ids[row["id"]] = split
            matches = [group for group in groups if row["id"].startswith(group + "_")]
            group = max(matches, key=len) if matches else None
            if not group or groups[group] != split:
                issues.append({"type": "group_registry_mismatch", "id": row["id"]})
            if group:
                group_splits[group].add(split)
            question_splits[_normal_text(row["question"])].add(split)
            for doc_id in row["doc_ids"]:
                documents[doc_id].add(split)
    if any(len(splits) > 1 for splits in group_splits.values()):
        issues.append({"type": "paraphrase_group_cross_split"})
    if any(len(splits) > 1 for splits in question_splits.values()):
        issues.append({"type": "identical_question_cross_split"})
    if annotations:
        if any(groups.get(row["group_id"]) != row["split"] for row in annotations):
            issues.append({"type": "loaded_annotation_group_mismatch"})
    fact_splits = defaultdict(set)
    if full_labels is not None:
        for row in full_labels:
            for value in row.get("raw_values", []):
                signature = _canonical({key: value.get(key) for key in
                                        ("company", "report_period", "metric", "value", "unit", "scope")})
                fact_splits[hashlib.sha256(signature.encode()).hexdigest()].add(row["split"])
    return {"status": "passed_public_group_checks" if not issues else "issues_found",
            "checks": {"public_ids_unique": not any(i["type"] == "question_id_cross_split" for i in issues),
                       "registered_group_isolation": not any("group" in i["type"] for i in issues),
                       "identical_question_isolation": not any(i["type"] == "identical_question_cross_split" for i in issues)},
            "counts": {split: sum(value == split for value in ids.values()) for split in ("train", "dev", "test")},
            "shared_document_ids": sorted(doc for doc, splits in documents.items() if len(splits) > 1),
            "fact_fingerprint_audit": {"status": "completed" if full_labels is not None else
                                       "not_run_before_test_authorization",
                                       "cross_split_fact_fingerprints": sum(len(s) > 1 for s in fact_splits.values())
                                       if full_labels is not None else None},
            "issues": issues,
            "boundary": "注册改写组不跨集；比较题可复用公开输入事实，不能宣称所有事实完全隔离。未见年份抽取未建立。"}


def span_coverage(support, results):
    start, end = support["line_start"], support["line_end"]
    intervals = sorted((max(start, item["line_start"]), min(end, item["line_end"]))
                       for item in results if item.get("doc_id") == support["doc_id"]
                       and item.get("pdf_page") == support["pdf_page"]
                       and item.get("line_start", end + 1) <= end
                       and item.get("line_end", start - 1) >= start)
    cursor = start
    for left, right in intervals:
        if left > cursor:
            break
        cursor = max(cursor, right + 1)
    return {"complete": cursor > end, "overlap": bool(intervals)}


def retrieval_comparison(index, annotations):
    """Use one fixed baseline configuration, no selection on these results."""
    settings = index.config.get("retrieval", index.config)
    k = settings["top_k"]
    rows = []
    for annotation in annotations:
        for mode in MODES:
            output = index.search(annotation["question"], mode=mode, top_k=k,
                                  doc_ids=annotation["doc_ids"], rrf_k=settings["rrf_k"],
                                  candidate_k=settings["candidate_k"])
            if output.get("ok") is not True:
                raise ValueError("A retrieval mode failed; no silent fallback")
            supports = annotation.get("supporting_evidence", []) if annotation["answerable"] else []
            covered = [span_coverage(span, output["results"]) for span in supports]
            rows.append({"id": annotation["id"], "group_id": annotation["group_id"],
                         "is_synthetic": annotation["is_synthetic"], "mode": mode, "k": k,
                         "denominator": len(supports), "complete": sum(c["complete"] for c in covered),
                         "overlap": sum(c["overlap"] for c in covered), "results": output["results"],
                         "index_version": output["index_version"], "configuration": output.get("config"),
                         "eligible_chunk_count": output.get("eligible_chunk_count")})
    metrics = []
    for subset in ("all", "real", "synthetic"):
        for mode in MODES:
            selected = [row for row in rows if row["mode"] == mode and
                        (subset == "all" or row["is_synthetic"] == (subset == "synthetic"))]
            positive = [row for row in selected if row["denominator"]]
            denominator = sum(row["denominator"] for row in positive)
            grouped = defaultdict(list)
            for row in positive:
                grouped[row["group_id"]].append(row["complete"] / row["denominator"])
            metrics.append({"subset": subset, "mode": mode, "k": k, "queries": len(selected),
                            "answerable_queries": len(positive), "evidence_denominator": denominator,
                            "support_complete": sum(row["complete"] for row in positive),
                            "support_overlap": sum(row["overlap"] for row in positive),
                            "recall_complete": sum(row["complete"] for row in positive) / denominator if denominator else None,
                            "recall_overlap": sum(row["overlap"] for row in positive) / denominator if denominator else None,
                            "all_evidence_complete": sum(row["complete"] == row["denominator"] for row in positive) / len(positive)
                            if positive else None,
                            "group_macro_complete": statistics.mean(statistics.mean(v) for v in grouped.values()) if grouped else None,
                            "independent_groups": len(grouped),
                            "unanswerable_queries": len(selected) - len(positive),
                            "status": "completed" if selected else "not_applicable"})
    return {"status": "completed", "configuration": index.config, "index_version": index.index_version,
            "metrics": metrics, "denominator_explanation": DENOMINATOR,
            "comparison_status": "single_fixed_configuration_no_before_after"}, rows


def _cap(status, reason):
    return {"status": status, "reason": reason}


def _metric(value):
    from enterprise_agent.evaluate import METRIC_ALIASES
    return METRIC_ALIASES.get(value, value)


def _decimal(value):
    result = Decimal(str(value).replace(",", ""))
    if not result.is_finite():
        raise ValueError("Nonfinite numeric record")
    return result


def _amount(value, unit):
    return _decimal(value) * AMOUNT_UNITS.get(unit, Decimal(1))


def _numeric_equal(expected, actual, tolerance):
    try:
        if expected["unit"] in AMOUNT_UNITS and actual["unit"] in AMOUNT_UNITS:
            return abs(_amount(expected["value"], expected["unit"]) -
                       _amount(actual["value"], actual["unit"])) <= tolerance * AMOUNT_UNITS[expected["unit"]]
        return expected["unit"] == actual["unit"] and abs(_decimal(expected["value"]) -
                                                            _decimal(actual["value"])) <= tolerance
    except (KeyError, InvalidOperation, ValueError, TypeError):
        return False


def _read_evidence(events):
    observed = {}
    for event in events:
        result = event.get("result") or {}
        if (event.get("name") in {"read_evidence", "read_document_fragment", "read_source_page",
                                  "read_evidence_context"} and result.get("ok")):
            if result.get("evidence_id"):
                observed[result["evidence_id"]] = result
            if isinstance(result.get("context"), dict):
                context = result["context"]
                observed[context["evidence_id"]] = context
    return observed


def _fact_citation_status(fact, observed):
    """Bind each fact to its own cited row; ambiguous financial columns stay human.

    Label dictionaries identify a row, never supply its value. The compared
    number is read from this run's actual quote. This deliberately does not
    attempt general text entailment or complex table-column reconstruction.
    """
    labels = {
        "rd_investment": ("研发投入", "研发投入总额", "研发投入合计", "研发投入金额"),
        "revenue": ("营业收入", "营收"), "rd_expense": ("研发费用",),
        "rd_intensity": ("研发投入总额占营业收入比例", "研发投入占营业收入比例", "研发强度"),
        "rd_personnel": ("研发人员数量", "研发人员数", "研发人员"),
    }.get(_metric(fact.get("metric")))
    if not labels:
        return "human_pending"
    references = fact.get("evidence_ids", [])
    if not references or any(ref not in observed for ref in references):
        return "fail"
    number_pattern = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?![\w.])")
    unit_pattern = re.compile(r"百万元|亿元|万元|千元|元|%|％")
    ambiguous = False
    matching_row_seen = False
    for reference in references:
        source = observed[reference]
        if fact.get("company") and source.get("company", source.get("document", {}).get("company")) != fact["company"]:
            continue
        lines = source.get("raw_text", "").splitlines()
        for i, line in enumerate(lines):
            values = number_pattern.findall(line)
            if not values:
                if any(label in _normal_text(line) for label in labels):
                    ambiguous = True
                continue
            prefix = line[:line.find(values[0])]
            prefix = re.sub(r"[（(](?:人民币)?(?:百万元|亿元|万元|千元|元|%|％)[）)]", "", prefix)
            prefix = _normal_text(prefix).strip("|：:")
            if prefix not in set(labels) | {"本期" + label for label in labels} | {"当期" + label for label in labels}:
                if any(label in _normal_text(line) for label in labels):
                    ambiguous = True
                continue
            matching_row_seen = True
            if not any(_decimal(value) == _decimal(fact["value"]) for value in values):
                continue
            units = set(unit_pattern.findall(line))
            if not units:
                for header in reversed(lines[max(0, i - 15):i]):
                    if "单位" in header and len(header) <= 150:
                        units = set(unit_pattern.findall(header))
                        break
            units = {"%" if value == "％" else value for value in units}
            if len(values) == 1 and units == {fact.get("unit")}:
                return "pass"
            ambiguous = True
    if ambiguous:
        return "human_pending"
    return "fail" if matching_row_seen or references else "human_pending"


def score_agent(annotation, exported):
    """Separate narrow observable checks; never call a model to judge itself."""
    expected = annotation["standard_answer"]
    applicable = {key: key != "calculation" or bool(annotation.get("calculation_program"))
                  for key in CAPABILITIES}
    if not expected["answerable"]:
        for key in ("number", "unit", "value_period", "metric_scope", "citation"):
            applicable[key] = False
    else:
        applicable["abstention"] = False
    default = {key: _cap("not_run" if applies else "not_applicable", "尚无对应实际模型执行")
               for key, applies in applicable.items()}
    if not exported:
        return {"status": "not_run", "mode": None, "capabilities": default, "category": "not_run"}
    run, events = exported["run"], exported.get("events", [])
    if run.get("mode") != "live_agent":
        return {"status": "excluded_non_live", "mode": run.get("mode"), "capabilities": default,
                "category": "not_live_agent"}
    report = run.get("report")
    if run.get("status") != "completed" or not report:
        return {"status": "run_failed", "mode": run["mode"],
                "capabilities": {key: _cap("not_run" if applies else "not_applicable",
                                          "模型已实际执行但未产出合格报告；该项正确性评分未执行，不据此声称原数值错误")
                                 for key, applies in applicable.items()},
                "category": "runtime_error"}
    if report.get("report_kind") == "knowledge_verification":
        return {"status": "wrong_task_contract", "mode": run["mode"], "capabilities": default,
                "category": "verification_not_financial_answer"}
    observed = _read_evidence(events)
    sources = {item["evidence_id"]: item for item in report.get("sources", [])}
    actuals = report.get("facts", []) + report.get("calculations", [])
    tolerance = _decimal(annotation.get("numeric_absolute_tolerance", "0.000001"))
    matches, used = [], set()
    for target in expected.get("values", []):
        candidates = [(i, item) for i, item in enumerate(actuals) if i not in used and
                      _metric(item.get("metric")) == _metric(target.get("metric"))]
        if candidates:
            i, item = max(candidates, key=lambda pair: (
                pair[1].get("company") == target.get("company"),
                pair[1].get("report_period") == target.get("report_period"), -pair[0]))
            used.add(i)
        else:
            item = None
        matches.append((target, item))
    caps = dict(default)
    if expected["answerable"]:
        caps["number"] = _cap("pass" if matches and all(item and _numeric_equal(target, item, tolerance)
                                                       for target, item in matches) else "fail",
                              "对齐指标后比较有限Decimal数值；金额按单位因子统一，不以模型置信度评分")
        caps["unit"] = _cap("pass" if matches and all(item and target["unit"] == item.get("unit")
                                                     for target, item in matches) else "fail",
                            "核对标准结果要求的单位；原始事实与计算结果单位分开")
        year_values = [(target, item) for target, item in matches if target.get("report_period")]
        if not year_values:
            caps["value_period"] = _cap("human_pending", "计算结果没有独立年份字段；需核验输入所属期及重述列")
        elif any(item is None or (item.get("report_period") is not None and
                                 str(item["report_period"]) != str(target["report_period"]))
                 for target, item in year_values):
            caps["value_period"] = _cap("fail", "声明的数值所属期缺失或不同；不是资料目录报告期")
        elif any(item.get("report_period") is None for _, item in year_values):
            caps["value_period"] = _cap("human_pending", "计算结果需分别核验操作数年度；不从来源目录猜测年份")
        else:
            caps["value_period"] = _cap("pass", "事实声明的所属期与标注相符；原表年份列解释仍需人工复核")
        identity_error = any(item is None or (target.get("company") and item.get("company") is not None
                                             and item["company"] != target["company"])
                             for target, item in matches)
        caps["metric_scope"] = _cap("fail" if identity_error else "human_pending",
                                    "指标标识或公司不一致" if identity_error else
                                    "指标标识已对齐，完整费用化/资本化、合并和重述口径仍需人工判断")
        supports = annotation.get("supporting_evidence", [])
        coverage = all(span_coverage(span, list(sources.values()))["complete"] for span in supports)
        refs = [ref for item in actuals for ref in item.get("evidence_ids", [])]
        citation_valid = all(ref in observed and ref in sources for ref in refs)
        quoted_text_equal = all(ref in observed and
                                _normal_text(sources[ref].get("raw_text", "")) ==
                                _normal_text(observed[ref].get("raw_text", "")) for ref in sources)
        binding = [_fact_citation_status(item, observed) for item in report.get("facts", [])]
        # A calculation's citations must support its source inputs, rather than
        # merely hit some globally relevant page. Multi-column input rows remain
        # human_pending even when the source range is completely covered.
        for calculation in report.get("calculations", []):
            input_references = calculation.get("evidence_ids", [])
            if not input_references or any(ref not in observed for ref in input_references):
                binding.append("fail")
                continue
            input_observed = {ref: observed[ref] for ref in input_references}
            actual_calculation = next((event.get("result") or {} for event in events if
                                       event.get("event_type") == "calculation" and
                                       (event.get("result") or {}).get("calculation_id") ==
                                       calculation.get("calculation_id")), {})
            input_unit = actual_calculation.get("input_unit", actual_calculation.get("from_unit"))
            operand_amounts = {_amount(value, input_unit) for value in actual_calculation.get("operands", [])}
            input_values = [value for value in annotation.get("raw_values", []) if
                            _amount(value["value"], value["unit"]) in operand_amounts]
            if not input_values:
                binding.append("human_pending")
            for raw_value in input_values:
                binding.append(_fact_citation_status({**raw_value, "evidence_ids": input_references},
                                                     input_observed))
        if not refs or not citation_valid or not quoted_text_equal or "fail" in binding:
            citation_status = "fail"
        elif not supports or not coverage or "human_pending" in binding or not binding:
            # A narrower quotation can genuinely support a simple claim while
            # omitting annotated table context. Count that retrieval gap in
            # Recall, but do not call the quotation false without evidence.
            citation_status = "human_pending"
        else:
            citation_status = "pass"
        caps["citation"] = _cap(citation_status,
                                "逐项绑定其实际引用的指标行及值、核对已读原文与支持位置；多列及复杂语义保留人工复核")
    else:
        abstained = report.get("answerable") is False and bool(report.get("missing_evidence"))
        if not abstained:
            caps["abstention"] = _cap("fail", "标准任务不可完整回答，模型未给出明确缺证说明")
        elif actuals:
            caps["abstention"] = _cap("human_pending", "拒答含部分数值；需核验其是否为有证据的部分事实而非缺证编造")
        else:
            caps["abstention"] = _cap("pass", "明确证据不足并说明缺少内容，未添加数值结论；具体语义仍可人工复核")
    if applicable["calculation"]:
        programs = annotation["calculation_program"]
        records = report.get("calculation_records", {})
        executed = {((event.get("result") or {}).get("calculation_id")):
                    event.get("result") for event in events if event.get("event_type") == "calculation"}
        actual_records = [records.get(item.get("calculation_id")) for item in report.get("calculations", [])]
        program_matches = []
        for program in programs:
            found = False
            for reported_record in actual_records:
                if not reported_record or reported_record.get("calculation_id") not in executed:
                    continue
                record = executed[reported_record["calculation_id"]]
                binding_fields = ("calculation_id", "operation", "operands", "input_unit", "unit",
                                  "result", "decimal_places", "rounding", "evidence_ids")
                if (_canonical({key: reported_record.get(key) for key in binding_fields}) !=
                        _canonical({key: record.get(key) for key in binding_fields})
                        or record.get("operation") != program["operation"]):
                    continue
                try:
                    inputs = record.get("operands", [])
                    if len(inputs) != len(program["operands"]):
                        continue
                    input_unit = record.get("input_unit", record.get("unit"))
                    equal_inputs = all(_amount(left, input_unit) == _amount(right, program["unit"])
                                       for left, right in zip(inputs, program["operands"], strict=True))
                    checked = deterministic_calculate(record["operation"], inputs, input_unit,
                                                       record.get("decimal_places"))
                    final = next(item for item in report["calculations"] if
                                 item.get("calculation_id") == record["calculation_id"])
                    found = (equal_inputs and _decimal(record["result"]) == _decimal(checked["result"])
                             and _decimal(final["value"]) == _decimal(record["result"])
                             and final["unit"] == checked["unit"]
                             and record.get("decimal_places") == program.get("decimal_places")
                             and abs(_decimal(program["result"]) - _decimal(record["result"])) <= tolerance)
                except (ValueError, KeyError, InvalidOperation, TypeError, StopIteration):
                    found = False
                if found:
                    break
            program_matches.append(found)
        caps["calculation"] = _cap("pass" if all(program_matches) else "fail",
                                   "核对实际工具ID、操作及操作数、确定性重算与最终报告；输入会计口径另行复核")
    statuses = {value["status"] for value in caps.values()}
    category = "calculation_error" if caps["calculation"]["status"] == "fail" else (
        "unsupported_fabrication" if caps["abstention"]["status"] == "fail" else (
            "read_or_report_error" if "fail" in statuses else "automatic_checks_pass_human_pending"))
    if expected["answerable"] and report.get("answerable") is not True:
        category = "incomplete_answer"
    return {"status": "scored", "mode": run["mode"], "capabilities": caps, "category": category,
            "answerability_match": report.get("answerable") is expected["answerable"],
            "observed_evidence": [{key: value for key, value in item.items() if key in
                                   {"evidence_id", "doc_id", "pdf_page", "line_start", "line_end", "source_version"}}
                                  for item in sources.values()]}


def _sqlite_export(root, task_id):
    path = Path(root) / "runtime/audit.sqlite3"
    if not path.exists():
        return None
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM runs WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            return None
        run = dict(row)
        for key in ("doc_ids", "model_info", "report", "error"):
            if run.get(key) is not None:
                run[key] = json.loads(run[key])
        events = []
        for event_row in db.execute("SELECT * FROM events WHERE task_id=? ORDER BY event_id", (task_id,)):
            event = dict(event_row)
            for key in ("arguments", "result", "evidence", "error"):
                if event.get(key) is not None:
                    event[key] = json.loads(event[key])
            events.append(event)
        return {"run": run, "events": events}


def _audit_run_rows(root):
    path = Path(root) / "runtime/audit.sqlite3"
    if not path.exists():
        return []
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY created_at,task_id")]
    for row in rows:
        for key in ("doc_ids", "model_info", "report", "error"):
            if row.get(key) is not None:
                row[key] = json.loads(row[key])
    return rows


def _public_model_config(root, provided=None):
    from enterprise_agent.config import ModelConfig
    def validated(public):
        # AuditStore deliberately redacts credential-shaped keys, including this
        # environment-variable name. Authentication location/contents are not
        # model-quality parameters; omit consistently for supplied and saved cfg.
        public = {key: value for key, value in public.items() if key != "api_key_env"}
        result = ModelConfig.model_validate(public).public_dict()
        result.pop("api_key_env")
        return result
    if provided is not None:
        return validated(provided)
    for run in reversed(_audit_run_rows(root)):
        if run["mode"] == "live_agent" and (run.get("model_info") or {}).get("variant") == "B":
            public = {key: value for key, value in run["model_info"].items()
                      if key in ModelConfig.model_fields}
            return validated(public)
    return None


def quality_fingerprint(root, index=None, model_public_configuration=None):
    """No model.json read: model parameters come from public audit/config input."""
    root = Path(root)
    config = index.config if index is not None else json.loads(
        (root / "config/retrieval.json").read_text(encoding="utf-8"))
    index_version = index.index_version if index is not None else json.loads(
        (root / config["index_dir"] / "manifest.json").read_text(encoding="utf-8"))["index_version"]
    files = ["src/enterprise_agent/quality_evaluation.py", "scripts/evaluate_rag_quality.py",
             "scripts/run_quality_agent_cases.py", "scripts/assess_quality_probes.py",
             "scripts/check_quality_hygiene.py",
             "src/enterprise_agent/quality_corpus.py", "src/enterprise_agent/quality_versions.py",
             "src/enterprise_agent/quality_feedback.py", "src/enterprise_agent/quality_ui.py",
             "app.py", "scripts/audit_quality_corpus.py", "scripts/demo_quality_revision.py",
             "src/enterprise_agent/agent.py",
             "src/enterprise_agent/rag_tools.py", "src/enterprise_agent/verification.py",
             "src/enterprise_agent/verification_tools.py", "prompts/system_rag.txt",
             "prompts/system_verification.txt", "data/evaluation/splits.json",
             "data/evaluation/questions_train.jsonl", "data/evaluation/questions_dev.jsonl",
             "data/evaluation/questions_test.jsonl", "data/corpus/catalog.json",
             "config/retrieval_frozen.json", "requirements-rag.lock.txt"]
    files.extend(str(path.relative_to(root)).replace("\\", "/") for path in
                 sorted((root / "data/evaluation").glob("annotations*.jsonl")))
    original_sources = {}
    for document in json.loads((root / "data/corpus/catalog.json").read_text(encoding="utf-8")):
        relative = document.get("pdf_path") or document.get("raw_path")
        path = (root / relative).resolve() if relative else None
        if path is not None and not path.is_relative_to((root / "data/raw").resolve()):
            raise ValueError("Source fingerprint must stay within registered raw directory")
        original_sources[document["doc_id"]] = _hash(path) if path is not None and path.exists() else "missing"
    return {"index_version": index_version, "retrieval_configuration": config,
            "source_sha256": {relative: _hash(root / relative) for relative in files if (root / relative).exists()},
            "original_source_sha256": original_sources,
            "model_public_configuration": _public_model_config(root, model_public_configuration),
            "scoring_version": "qa-v1.0"}


def freeze_quality_plan(root, index=None, *, model_public_configuration=None):
    root = Path(root)
    fingerprint = quality_fingerprint(root, index, model_public_configuration)
    path = root / OUTPUT_RELATIVE / "freeze.evaluation-only.json"
    frozen = {"created_at": _now(), "status": "frozen_from_dev_fixed_baseline",
              "fingerprint": fingerprint, "test_history": "historical_fixed_regression_not_unseen",
              "test_requires_explicit_authorization": True,
              "selection": "No new parameter selection: retain existing dev-frozen baseline."}
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if previous["fingerprint"] != fingerprint:
            raise ValueError("Existing quality freeze differs; preserve it and create another version")
        return previous
    _write(path, frozen)
    return frozen


def assert_quality_freeze(root, index=None, *, allow_historical_test=False,
                          model_public_configuration=None):
    if not allow_historical_test:
        raise ValueError("Explicit historical-test authorization required")
    path = Path(root) / OUTPUT_RELATIVE / "freeze.evaluation-only.json"
    if not path.exists():
        raise ValueError("Quality plan must be frozen before test")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    if frozen["fingerprint"] != quality_fingerprint(root, index, model_public_configuration):
        raise ValueError("Quality plan/index/config/prompt/model parameters drifted after freeze")
    return frozen


def assert_freeze(root, index=None, *, model_public_configuration=None):
    """Gate for a driver's explicitly authorized historical-test branch."""
    return assert_quality_freeze(root, index, allow_historical_test=True,
                                model_public_configuration=model_public_configuration)


def diagnose_case(root, index, annotation, exported, ranking=None):
    """Locate an observable failing stage, not an unproved causal diagnosis."""
    from enterprise_agent.catalog import DataCatalog
    catalog = DataCatalog(root)
    supports = annotation.get("supporting_evidence", []) if annotation["answerable"] else []
    for support in supports:
        document = catalog._documents.get(support["doc_id"])
        if not document:
            return {"category": "source_missing", "boundary": "标注支持文档未登记"}
        relative = document.get("pdf_path") or document.get("raw_path")
        if not relative or not (Path(root) / relative).exists():
            return {"category": "source_missing", "boundary": "登记原文件不存在"}
        if _hash(Path(root) / relative) != document.get("sha256"):
            return {"category": "source_integrity_error", "boundary": "登记文件哈希与现存文件不同"}
        try:
            fragment = catalog.read_fragment(support["doc_id"], support["pdf_page"],
                                              support["line_start"],
                                              min(80, support["line_end"] - support["line_start"] + 1))
        except (ValueError, OSError, KeyError):
            return {"category": "parse_error", "boundary": "登记解析页/行不可读取"}
        if "fail" in fragment.get("parse_status", "").lower():
            return {"category": "parse_error", "boundary": "原页已登记解析失败，不能把空文本当没有事实"}
        if support.get("quote") and _normal_text(support["quote"]) != _normal_text(fragment["raw_text"]):
            return {"category": "source_or_annotation_discrepancy", "boundary": "登记原文与标签引文不一致，尚需人工区分解析或标注问题"}
        if getattr(index, "chunks", None) is not None and not span_coverage(support, index.chunks)["complete"]:
            return {"category": "chunking_error", "boundary": "所有已索引片段并集也未覆盖所需来源位置"}
    if exported is None:
        return {"category": "not_run", "boundary": "尚无该题实际Agent运行，不推断读取或计算能力"}
    run, events = exported["run"], exported.get("events", [])
    if run.get("mode") != "live_agent":
        return {"category": "not_live_agent", "boundary": "合同注入或工具演示排除出真实模型成绩"}
    configuration = next((event.get("result") for event in events if
                          event.get("name") == "retrieval_scope"), {}) or {}
    effective = configuration.get("effective_doc_ids", run.get("doc_ids", []))
    if any(support["doc_id"] not in effective for support in supports):
        return {"category": "filter_exclusion", "boundary": "本次任务范围/日期条件排除了支持资料；需区分正确历史过滤与题目条件问题"}
    score = score_agent(annotation, exported)
    if score["status"] == "run_failed":
        validation = (run.get("error") or {}).get("validation_code")
        return {"category": "report_validation_failure" if run.get("status") == "invalid_report" else "runtime_error",
                "boundary": ("实际报告校验拦截：" + validation + "；不证明原数值错误") if validation else
                            run.get("termination_reason")}
    searched = []
    for event in events:
        result = event.get("result") or {}
        if event.get("name") == "search_evidence" and result.get("ok"):
            searched.extend(result.get("results", []))
    read = list(_read_evidence(events).values())
    retrieval_complete = all(span_coverage(span, searched)["complete"] for span in supports) if supports else None
    read_complete = all(span_coverage(span, read)["complete"] for span in supports) if supports else None
    category = score["category"]
    if supports and not read_complete:
        category = "read_error" if retrieval_complete else "retrieval_error"
    return {"category": category, "retrieval_complete": retrieval_complete, "read_complete": read_complete,
            "boundary": "阶段位置依据实际证据覆盖和工具结果；不把未命中本身判为待核事实错误"}


def aggregate_agent(cases):
    metrics = []
    for subset in ("all", "real", "synthetic"):
        selected = [row for row in cases if subset == "all" or row["is_synthetic"] == (subset == "synthetic")]
        for capability in CAPABILITIES:
            counts = Counter(row["capabilities"][capability]["status"] for row in selected)
            eligible = len(selected) - counts["not_applicable"]
            scored = counts["pass"] + counts["fail"]
            metrics.append({"subset": subset, "capability": capability, "eligible_cases": eligible,
                            "scored_cases": scored, "passed": counts["pass"], "failed": counts["fail"],
                            "human_pending": counts["human_pending"], "not_run": counts["not_run"],
                            "rate": counts["pass"] / scored if scored else None,
                            "scored_coverage": scored / eligible if eligible else None})
    return {"status": "scored_partial" if any(row["status"] == "scored" for row in cases) else "not_run",
            "metrics": metrics,
            "denominator_explanation": "每个能力rate分母仅是实际可自动判定的pass+fail题数；另列应检查题数、未运行和待人审。未运行不冒充错误或成功，人审不强判通过。"}


def score_public_tasks(root, index, annotations, predictions_path=None):
    public = {row["id"]: row for row in public_queries(root, annotations[0]["split"])} if annotations else {}
    mapping = {}
    if predictions_path:
        predictions = [json.loads(line) for line in Path(predictions_path).read_text(encoding="utf-8").splitlines() if line]
        if any(set(row) != {"id", "task_id"} for row in predictions):
            raise ValueError("Prediction pointers contain only public id and actual SQLite task_id")
        if len({row["id"] for row in predictions}) != len(predictions) or set(row["id"] for row in predictions) - set(public):
            raise ValueError("Duplicate/out-of-split prediction id")
        mapping = {row["id"]: row["task_id"] for row in predictions}
    else:
        for run in _audit_run_rows(root):
            if (run.get("model_info") or {}).get("variant") != "B":
                continue
            for id_, query in public.items():
                if _normal_text(run["question"]) == _normal_text(query["question"]) and set(run["doc_ids"]) == set(query["doc_ids"]):
                    mapping[id_] = run["task_id"]
    cases, private = [], []
    for annotation in annotations:
        exported = _sqlite_export(root, mapping[annotation["id"]]) if annotation["id"] in mapping else None
        if exported:
            run = exported["run"]
            query = public[annotation["id"]]
            if (_normal_text(run["question"]) != _normal_text(query["question"])
                    or set(run["doc_ids"]) != set(query["doc_ids"])
                    or (run.get("model_info") or {}).get("variant") != "B"):
                raise ValueError("Prediction pointer does not match public B-task input in SQLite")
        result = score_agent(annotation, exported)
        diagnosis = diagnose_case(root, index, annotation, exported)
        row = {"id": annotation["id"], "question": annotation["question"], "split": annotation["split"],
               "is_synthetic": annotation["is_synthetic"], "origin": "matched_public_question",
               "task_id": (exported or {}).get("run", {}).get("task_id"),
               **result, "category": diagnosis["category"], "diagnostic_boundary": diagnosis["boundary"],
               "human_review_status": "pending", "comparison_status": "not_run_before_after"}
        cases.append(row)
        private.append({"id": annotation["id"], "annotation": annotation,
                        "diagnosis": diagnosis, "scoring": result,
                        "actual_task_id": row["task_id"]})
    return aggregate_agent(cases), cases, private


def historical_inventory(root):
    counts = defaultdict(Counter)
    records = []
    for run in _audit_run_rows(root):
        variant = (run.get("model_info") or {}).get("variant")
        if variant not in {"B", "V"}:
            continue
        counts[(variant, run["mode"])][run["status"]] += 1
        records.append({"task_id": run["task_id"], "variant": variant, "mode": run["mode"],
                        "status": run["status"], "model_calls": run["model_calls"],
                        "tool_calls": run["tool_calls"], "origin": "historical_observable_audit",
                        "quality_score": "not_scored_without_matching_public_task_and_label"})
    return {"status": "completed" if records else "not_run",
            "modes": [{"variant": variant, "mode": mode, "attempts": sum(counter.values()),
                       "statuses": dict(counter)} for (variant, mode), counter in sorted(counts.items())],
            "records": records,
            "boundary": "真实调用/工具演示/合同测试分开；历史运行完成仅说明产出了通过格式校验的记录，不能当答案正确率。"}


def publication_filter_checks(root, index):
    """Source-metadata probes, no test answer labels and no model prediction."""
    from enterprise_agent.catalog import DataCatalog
    documents = DataCatalog(root).documents
    targets = [doc for doc in documents if doc["doc_id"] == "haier_2024" or
               (doc.get("is_synthetic") and "correction" in doc["doc_id"])]
    settings = index.config.get("retrieval", index.config)
    cases = []
    for target in targets:
        published = date.fromisoformat(target["publication_date"])
        scope = [doc["doc_id"] for doc in documents if doc.get("company") == target.get("company")
                 and doc.get("report_period") == target.get("report_period")]
        for available_on in ((published - timedelta(days=1)).isoformat(), published.isoformat()):
            for mode in MODES:
                result = index.search("研发投入 更正", mode=mode, top_k=settings["top_k"],
                                      doc_ids=scope, available_on=available_on,
                                      rrf_k=settings["rrf_k"], candidate_k=settings["candidate_k"])
                if not result.get("ok"):
                    raise ValueError("Publication filter check failed without fallback")
                leakage = [row for row in result["results"] if row.get("publication_date", "9999") > available_on]
                should_exclude = target["publication_date"] > available_on
                visible = any(row["doc_id"] == target["doc_id"] for row in result["results"])
                direct_read_denied = None
                if should_exclude:
                    chunk = next((row for row in getattr(index, "chunks", []) if row["doc_id"] == target["doc_id"]), None)
                    if chunk:
                        try:
                            index.read(chunk["evidence_id"], doc_ids=scope, available_on=available_on)
                        except (ValueError, RuntimeError):
                            direct_read_denied = True
                        else:
                            direct_read_denied = False
                cases.append({"case": target["doc_id"] + ":" + available_on, "mode": "tool_demo",
                              "retrieval_mode": mode, "is_synthetic": target.get("is_synthetic", False),
                              "available_on": available_on, "report_period": target["report_period"],
                              "publication_date": target["publication_date"], "doc_ids": scope,
                              "future_result_count": len(leakage), "target_returned": visible,
                              "direct_read_denied": direct_read_denied,
                              "status": "pass" if not leakage and (not should_exclude or
                                                                     (not visible and direct_read_denied is not False)) else "fail",
                              "boundary": "仅验证截止日期资格与不能读取未来原文；公布后不要求排名一定命中，不证明模型正确选择了更正值。"})
    return {"status": "completed" if cases else "not_run", "cases": cases,
            "correction_value_selection": "not_scored_by_filter_probe"}


def evaluate_quality(root, index, *, split="dev", predictions_path=None,
                     allow_historical_test=False, run_filter_checks=True):
    root = Path(root)
    annotations = load_annotations(root, split, index=index, allow_historical_test=allow_historical_test)
    retrieval, rankings = retrieval_comparison(index, annotations)
    agent, cases, private_cases = score_public_tasks(root, index, annotations, predictions_path)
    full_labels = None
    if split == "test":
        full_labels = (load_annotations(root, "train") + load_annotations(root, "dev") + annotations)
    split_audit = audit_splits(root, annotations, full_labels=full_labels)
    filters = publication_filter_checks(root, index) if run_filter_checks else {"status": "not_run", "cases": []}
    inventory = historical_inventory(root)
    summary = {"schema_version": PUBLIC_SCHEMA, "created_at": _now(), "status": "completed",
               "split": split, "annotation_review_status": REVIEW_STATUS,
               "test_history": "historical_fixed_regression_not_unseen" if split == "test" else
                               "test_not_run_this_quality_stage",
               "retrieval": retrieval, "agent": agent, "split_audit": split_audit,
               "filter_checks": filters, "historical_audit": inventory,
               "error_counts": dict(Counter(row["category"] for row in cases)),
               "limitations": LIMITATIONS, "before_after_comparison": {"status": "not_run",
                               "reason": "No paired Agent experiment at identical public task/configuration."}}
    output = root / OUTPUT_RELATIVE
    details = {"evaluation_only": True, "split": split, "created_at": summary["created_at"],
               "annotation_sha256": _hash(root / "data/evaluation/annotations.jsonl"),
               "fingerprint": quality_fingerprint(root, index),
               "rankings": rankings, "cases": private_cases}
    # Archive every previous public generation; do not erase earlier runs/results.
    if (output / "summary.public.json").exists():
        previous = json.loads((output / "summary.public.json").read_text(encoding="utf-8"))
        stamp = re.sub(r"[^0-9]", "", previous["created_at"])
        _write(output / "history" / f"{stamp}-summary.public.json", previous)
        previous_cases = json.loads((output / "cases.public.json").read_text(encoding="utf-8"))
        _write(output / "history" / f"{stamp}-cases.public.json", previous_cases)
    _write(output / "summary.public.json", summary)
    _write(output / "cases.public.json", {"schema_version": PUBLIC_SCHEMA, "split": split,
                                          "created_at": summary["created_at"], "cases": cases})
    _write(output / f"details-{split}-{re.sub(r'[^0-9]', '', summary['created_at'])}.evaluation-only.json", details)
    return summary
