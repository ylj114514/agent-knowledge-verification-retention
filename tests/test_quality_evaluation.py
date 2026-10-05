"""Quality scoring contracts use fictional fixtures, never performance evidence."""

import copy
import hashlib
import json

import pytest

from enterprise_agent.quality_evaluation import (
    OUTPUT_RELATIVE,
    aggregate_agent,
    assert_freeze,
    audit_splits,
    diagnose_case,
    evaluate_quality,
    freeze_quality_plan,
    load_annotations,
    public_queries,
    retrieval_comparison,
    score_agent,
    span_coverage,
)


TEXT = "2024 年度研发数据\n单位：万元\n研发投入 5000\n营业收入 100000"
SOURCE = {"evidence_id": "e1", "doc_id": "d1", "pdf_page": 1,
          "line_start": 1, "line_end": 4, "company": "虚构甲", "report_period": "2024",
          "source_version": "source-hash", "raw_text": TEXT}


def annotation():
    value = {"company": "虚构甲", "report_period": "2024", "metric": "rd_investment",
             "value": "5000", "unit": "万元", "scope": "费用化和资本化合计"}
    return {"id": "dev_group_fact_1", "group_id": "dev_group", "split": "dev",
            "question": "请查询虚构甲2024年研发投入，保留原单位。", "doc_ids": ["d1"],
            "is_synthetic": True, "answerable": True, "supporting_evidence": [{
                "doc_id": "d1", "pdf_page": 1, "line_start": 1, "line_end": 4,
                "quote": TEXT}], "standard_answer": {"answerable": True, "values": [value],
                "text": "EVALUATOR_ONLY_GOLD_TEXT"}, "raw_values": [value],
            "calculation_program": [], "numeric_absolute_tolerance": "0.000001"}


def exported(**fact_overrides):
    item = {"company": "虚构甲", "report_period": "2024", "metric": "rd_investment",
            "value": "5000", "unit": "万元", "statement": "实际读取的研发投入。",
            "evidence_ids": ["e1"], **fact_overrides}
    return {"run": {"mode": "live_agent", "status": "completed", "doc_ids": ["d1"],
                    "question": annotation()["question"], "model_info": {"variant": "B"},
                    "report": {"answerable": True, "facts": [item], "calculations": [],
                               "sources": [dict(SOURCE)], "calculation_records": {},
                               "missing_evidence": [], "judgments": []}},
            "events": [{"event_type": "tool", "name": "read_evidence", "result": {
                "ok": True, **SOURCE}}]}


class FixtureIndex:
    """Deterministic retrieval interface for metric contracts, not semantic BGE."""

    index_version = "quality-contract-index"
    config = {"index_dir": "data/indexes/current", "retrieval": {
        "top_k": 5, "rrf_k": 60, "candidate_k": 20, "default_mode": "bm25"}}
    chunks = [{**SOURCE, "publication_date": "2025-03-20"}]

    def search(self, query, **kwargs):
        eligible = [item for item in self.chunks if item["doc_id"] in kwargs["doc_ids"]
                    and (kwargs.get("available_on") is None or
                         item["publication_date"] <= kwargs["available_on"])]
        return {"ok": True, "index_version": self.index_version, "results": eligible,
                "config": kwargs, "eligible_chunk_count": len(eligible)}

    def read(self, evidence_id, doc_ids=None, available_on=None):
        row = next(item for item in self.chunks if item["evidence_id"] == evidence_id)
        if row["doc_id"] not in doc_ids or (available_on and row["publication_date"] > available_on):
            raise ValueError("future or outside scope")
        return {"ok": True, **row}


@pytest.fixture
def quality_root(tmp_path):
    corpus = tmp_path / "data/corpus"
    corpus.mkdir(parents=True)
    raw = tmp_path / "data/raw"
    raw.mkdir()
    (raw / "d1.txt").write_text(TEXT, encoding="utf-8")
    (corpus / "d1.json").write_text(json.dumps([{
        "pdf_page": 1, "printed_page": "1", "parse_status": "synthetic_fixture", "text": TEXT,
    }], ensure_ascii=False), encoding="utf-8")
    (corpus / "catalog.json").write_text(json.dumps([{
        "doc_id": "d1", "company": "虚构甲", "report_period": "2024", "is_synthetic": True,
        "url": "synthetic://contract", "publication_date": "2025-03-20",
        "raw_path": "data/raw/d1.txt", "pages_path": "data/corpus/d1.json",
        "sha256": hashlib.sha256((raw / "d1.txt").read_bytes()).hexdigest(),
    }], ensure_ascii=False), encoding="utf-8")
    evaluation = tmp_path / "data/evaluation"
    evaluation.mkdir()
    ids = {}
    for split in ("train", "dev", "test"):
        id_ = f"{split}_group_fact_1"
        question = annotation()["question"] if split == "dev" else f"{split} 的公开问题"
        (evaluation / f"questions_{split}.jsonl").write_text(json.dumps({
            "id": id_, "question": question, "doc_ids": ["d1"],
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        ids[split] = [id_]
    (evaluation / "splits.json").write_text(json.dumps({
        "ids": ids, "groups": {f"{split}_group": split for split in ids},
    }), encoding="utf-8")
    # Invalid test gold catches accidental parsing while selecting dev labels.
    (evaluation / "annotations.jsonl").write_text(
        json.dumps(annotation(), ensure_ascii=False) + '\n{"split":"test","standard_answer":BAD}\n',
        encoding="utf-8")
    config = tmp_path / "config"
    config.mkdir()
    (config / "retrieval.json").write_text(json.dumps(FixtureIndex.config), encoding="utf-8")
    index_dir = tmp_path / "data/indexes/current"
    index_dir.mkdir(parents=True)
    (index_dir / "manifest.json").write_text(json.dumps({"index_version": FixtureIndex.index_version}),
                                            encoding="utf-8")
    return tmp_path


def test_dev_loader_never_parses_other_split_gold(quality_root):
    assert load_annotations(quality_root, "dev")[0]["id"] == "dev_group_fact_1"
    with pytest.raises(ValueError, match="explicit authorization"):
        load_annotations(quality_root, "test", index=FixtureIndex())


def test_public_query_export_rejects_accidental_gold(quality_root):
    path = quality_root / "data/evaluation/questions_dev.jsonl"
    row = public_queries(quality_root, "dev")[0]
    row["standard_answer"] = "must never enter Agent"
    path.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="only id/question/doc_ids"):
        public_queries(quality_root, "dev")


def test_public_group_audit_does_not_claim_disjoint_facts(quality_root):
    audit = audit_splits(quality_root, [annotation()])
    assert audit["status"] == "passed_public_group_checks"
    assert audit["shared_document_ids"] == ["d1"]
    assert audit["fact_fingerprint_audit"]["status"] == "not_run_before_test_authorization"
    path = quality_root / "data/evaluation/splits.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["groups"]["dev_group"] = "train"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert audit_splits(quality_root)["status"] == "issues_found"


def test_union_recall_denominator_and_subsets_are_explicit():
    support = annotation()["supporting_evidence"][0]
    assert span_coverage(support, [{**SOURCE, "line_end": 2}, {**SOURCE, "line_start": 3}])["complete"]
    assert not span_coverage(support, [{**SOURCE, "line_end": 2}])["complete"]
    summary, _ = retrieval_comparison(FixtureIndex(), [annotation()])
    synthetic = [row for row in summary["metrics"] if row["subset"] == "synthetic"]
    assert all(row["evidence_denominator"] == 1 and row["recall_complete"] == 1 for row in synthetic)
    assert all(row["status"] == "not_applicable" and row["recall_complete"] is None
               for row in summary["metrics"] if row["subset"] == "real")


def test_scoring_separates_year_unit_and_semantic_review():
    good = score_agent(annotation(), exported())
    assert good["capabilities"]["number"]["status"] == "pass"
    assert good["capabilities"]["unit"]["status"] == "pass"
    assert good["capabilities"]["value_period"]["status"] == "pass"
    assert good["capabilities"]["metric_scope"]["status"] == "human_pending"
    assert good["capabilities"]["citation"]["status"] == "pass"
    wrong_year = score_agent(annotation(), exported(report_period="2023"))
    assert wrong_year["capabilities"]["number"]["status"] == "pass"
    assert wrong_year["capabilities"]["value_period"]["status"] == "fail"
    converted = score_agent(annotation(), exported(value="0.5", unit="亿元"))
    assert converted["capabilities"]["number"]["status"] == "pass"
    assert converted["capabilities"]["unit"]["status"] == "fail"
    wrong_metric = score_agent(annotation(), exported(metric="rd_expense"))
    assert wrong_metric["capabilities"]["metric_scope"]["status"] == "fail"


def test_unread_citation_and_non_live_model_do_not_pass():
    unseen = exported()
    unseen["events"] = []
    assert score_agent(annotation(), unseen)["capabilities"]["citation"]["status"] == "fail"
    unseen["run"]["mode"] = "contract_test"
    result = score_agent(annotation(), unseen)
    assert result["status"] == "excluded_non_live"
    assert result["capabilities"]["number"]["status"] == "not_run"


def test_failed_report_is_not_proof_of_wrong_source_number(quality_root):
    run = exported()
    run["run"].update(status="invalid_report", error={"validation_code":
                        "numeric_judgment_requires_evidence_bearing_record"})
    scored = score_agent(annotation(), run)
    assert scored["status"] == "run_failed"
    assert scored["capabilities"]["number"]["status"] == "not_run"
    assert diagnose_case(quality_root, FixtureIndex(), annotation(), run)["category"] == "report_validation_failure"


def test_abstention_and_unsupported_answer_are_distinct():
    label = annotation()
    label.update(answerable=False, supporting_evidence=[], raw_values=[], calculation_program=[])
    label["standard_answer"] = {"answerable": False, "values": []}
    result = exported()
    result["run"]["report"].update(answerable=False, facts=[], missing_evidence=["资料未包含该指标。"])
    assert score_agent(label, result)["capabilities"]["abstention"]["status"] == "pass"
    result["run"]["report"].update(answerable=True)
    assert score_agent(label, result)["category"] == "unsupported_fabrication"


def test_actual_calculation_requires_id_operation_inputs_and_result():
    label = annotation()
    label["standard_answer"]["values"] = [{"metric": "rd_intensity", "value": "5", "unit": "%"}]
    label["calculation_program"] = [{"operation": "percentage", "operands": ["5000", "100000"],
                                    "unit": "万元", "result_unit": "%", "result": "5", "decimal_places": 2}]
    prediction = exported()
    record = {"calculation_id": "calc1", "operation": "percentage", "operands": ["5000", "100000"],
              "input_unit": "万元", "unit": "%", "result": "5", "decimal_places": 2,
              "evidence_ids": ["e1"]}
    item = {"metric": "rd_intensity", "value": "5", "unit": "%", "calculation_id": "calc1", "evidence_ids": ["e1"]}
    prediction["run"]["report"].update(facts=[], calculations=[item], calculation_records={"calc1": record})
    prediction["events"].append({"event_type": "calculation", "name": "calculate", "result": copy.deepcopy(record)})
    assert score_agent(label, prediction)["capabilities"]["calculation"]["status"] == "pass"
    record["operands"] = ["5000", "200000"]
    assert score_agent(label, prediction)["capabilities"]["calculation"]["status"] == "fail"


def test_same_calculation_id_cannot_replace_actual_tool_program():
    label = annotation()
    label["standard_answer"]["values"] = [{"metric": "rd_intensity", "value": "50", "unit": "%"}]
    label["calculation_program"] = [{"operation": "percentage", "operands": ["1000", "2000"],
                                    "unit": "万元", "result_unit": "%", "result": "50", "decimal_places": 2}]
    prediction = exported()
    claimed = {"calculation_id": "calc1", "operation": "percentage", "operands": ["1000", "2000"],
               "input_unit": "万元", "unit": "%", "result": "50", "decimal_places": 2,
               "evidence_ids": ["e1"]}
    actual = {"calculation_id": "calc1", "operation": "add", "operands": ["1", "2"],
              "input_unit": "数值", "unit": "数值", "result": "3", "evidence_ids": ["e1"]}
    prediction["run"]["report"].update(facts=[], calculations=[{
        "metric": "rd_intensity", "value": "50", "unit": "%", "calculation_id": "calc1",
        "evidence_ids": ["e1"]}], calculation_records={"calc1": claimed})
    prediction["events"].append({"event_type": "calculation", "name": "calculate", "result": actual})
    assert score_agent(label, prediction)["capabilities"]["calculation"]["status"] == "fail"


def test_facts_cannot_cross_swap_globally_relevant_citations():
    label = annotation()
    revenue = {"metric": "revenue", "value": "100000", "unit": "万元",
               "company": "虚构甲", "report_period": "2024"}
    label["standard_answer"]["values"].append(revenue)
    label["supporting_evidence"] = [
        {"doc_id": "d1", "pdf_page": 1, "line_start": 1, "line_end": 3},
        {"doc_id": "d1", "pdf_page": 1, "line_start": 4, "line_end": 6}]
    source_rd = {**SOURCE, "line_end": 3, "raw_text": "2024 年度研发数据\n单位：万元\n研发投入 5000"}
    source_revenue = {**SOURCE, "evidence_id": "e2", "line_start": 4, "line_end": 6,
                      "raw_text": "2024 年度收入数据\n单位：万元\n营业收入 100000"}
    prediction = exported()
    prediction["run"]["report"]["facts"].append({**revenue, "evidence_ids": ["e2"]})
    prediction["run"]["report"]["sources"] = [source_rd, source_revenue]
    prediction["events"] = [{"event_type": "tool", "name": "read_evidence", "result": {"ok": True, **source}}
                            for source in [source_rd, source_revenue]]
    assert score_agent(label, prediction)["capabilities"]["citation"]["status"] == "pass"
    prediction["run"]["report"]["facts"][0]["evidence_ids"] = ["e2"]
    prediction["run"]["report"]["facts"][1]["evidence_ids"] = ["e1"]
    result = score_agent(label, prediction)
    assert result["capabilities"]["number"]["status"] == "pass"
    assert result["capabilities"]["citation"]["status"] == "fail"


def test_incomplete_annotated_context_is_not_proof_of_false_citation():
    label = annotation()
    prediction = exported()
    narrowed = {**SOURCE, "line_end": 3,
                "raw_text": "2024 年度研发数据\n单位：万元\n研发投入 5000"}
    prediction["run"]["report"]["sources"] = [narrowed]
    prediction["events"][0]["result"] = {"ok": True, **narrowed}
    assert not span_coverage(label["supporting_evidence"][0], [narrowed])["complete"]
    result = score_agent(label, prediction)
    assert result["capabilities"]["number"]["status"] == "pass"
    assert result["capabilities"]["citation"]["status"] == "human_pending"


def test_freeze_gates_test_and_detects_public_parameter_drift(quality_root):
    with pytest.raises(ValueError, match="must be frozen"):
        assert_freeze(quality_root, FixtureIndex())
    frozen = freeze_quality_plan(quality_root, FixtureIndex())
    assert assert_freeze(quality_root, FixtureIndex()) == frozen
    index = FixtureIndex()
    index.config = copy.deepcopy(index.config)
    index.config["retrieval"]["top_k"] = 3
    with pytest.raises(ValueError, match="drifted"):
        assert_freeze(quality_root, index)


def test_freeze_detects_label_bytes_change_without_parsing_test_gold(quality_root):
    freeze_quality_plan(quality_root, FixtureIndex())
    path = quality_root / "data/evaluation/annotations.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="drifted"):
        assert_freeze(quality_root, FixtureIndex())


def test_freeze_public_model_parameters_ignore_redacted_credential_location(quality_root):
    from enterprise_agent.audit import AuditStore
    from enterprise_agent.config import ModelConfig
    store = AuditStore(quality_root / "runtime/audit.sqlite3")
    configuration = ModelConfig(model_name="contract-model").public_dict()
    store.start_run("配置合同", ["d1"], mode="live_agent",
                    model_info={**configuration, "variant": "B"})
    frozen = freeze_quality_plan(quality_root, FixtureIndex())
    assert "api_key_env" not in frozen["fingerprint"]["model_public_configuration"]
    assert_freeze(quality_root, FixtureIndex(), model_public_configuration=configuration)


def test_public_artifacts_never_include_gold_and_archive_prior_generation(quality_root):
    result = evaluate_quality(quality_root, FixtureIndex(), run_filter_checks=False)
    assert result["agent"]["status"] == "not_run"
    directory = quality_root / OUTPUT_RELATIVE
    public = (directory / "summary.public.json").read_text(encoding="utf-8") + (directory / "cases.public.json").read_text(encoding="utf-8")
    for forbidden in ("EVALUATOR_ONLY_GOLD_TEXT", "standard_answer", "supporting_evidence", "raw_values", "calculation_program"):
        assert forbidden not in public
    assert any("EVALUATOR_ONLY_GOLD_TEXT" in path.read_text(encoding="utf-8")
               for path in directory.glob("*.evaluation-only.json"))
    evaluate_quality(quality_root, FixtureIndex(), run_filter_checks=False)
    assert len(list((directory / "history").glob("*.public.json"))) == 2


def test_agent_rate_denominator_excludes_unrun_and_human_pending():
    scored = score_agent(annotation(), exported())
    unrun = score_agent(annotation(), None)
    cases = [{"is_synthetic": True, **scored}, {"is_synthetic": True, **unrun}]
    summary = aggregate_agent(cases)
    number = next(row for row in summary["metrics"] if row["subset"] == "synthetic" and row["capability"] == "number")
    assert number["eligible_cases"] == 2 and number["scored_cases"] == 1
    assert number["rate"] == 1 and number["scored_coverage"] == 0.5 and number["not_run"] == 1
    scope = next(row for row in summary["metrics"] if row["subset"] == "synthetic" and row["capability"] == "metric_scope")
    assert scope["rate"] is None and scope["human_pending"] == 1
