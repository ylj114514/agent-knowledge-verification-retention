"""Controlled model plumbing checks; not public benchmark predictions."""
import json
from pathlib import Path

from langchain_core.messages import AIMessage

from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.config import ModelConfig


class PlumbingModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def bind_tools(self, tools, **kwargs):
        parent = self

        class Bound:
            def invoke(self, messages, **invoke_kwargs):
                return parent.take(messages, True)

        return Bound()

    def take(self, messages, tools_enabled):
        self.requests.append((messages, tools_enabled))
        return next(self.responses)

    def invoke(self, messages, **kwargs):
        return self.take(messages, False)


def setup(tmp_path, monkeypatch):
    import enterprise_agent.public_benchmark_data

    class Catalog:
        def __init__(self, root, version):
            pass

        def table(self, table_id):
            return {"table_id": "plumbing.csv", "caption": "Engineering fixture only", "headers": ["x"],
                    "rows": [["1"]], "source_version": "fixture", "source_url": "https://example.invalid/x",
                    "original_csv_sha256": "a" * 64}

    monkeypatch.setattr(enterprise_agent.public_benchmark_data, "PublicBenchmarkCatalog", Catalog)
    (tmp_path / "prompts").mkdir()
    source = Path(__file__).resolve().parents[1] / "prompts/system_public_verification.txt"
    (tmp_path / "prompts/system_public_verification.txt").write_bytes(source.read_bytes())
    return {"runtime_dir": tmp_path / "isolated", "prompt_profile": "public_benchmark_v1",
            "benchmark_version": "fixture", "benchmark_task": {"sample_id": "plumbing-1", "table_id": "plumbing.csv",
                "statement": "Controlled plumbing only", "language": "en"}, "context_mode": "compact_v1",
            "tool_contract": "v2", "progress_feedback": True, "finalize_last_call": True}


def read_response():
    return AIMessage(content="", tool_calls=[{"id": "fixturecall", "type": "tool_call", "name": "read_table",
                                              "args": {"table_id": "plumbing.csv"}}])


def test_last_request_really_has_no_tools_and_preserves_original_audit(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    model = PlumbingModel([read_response(), AIMessage(content=json.dumps({
        "prediction": "insufficient_evidence", "evidence_ids": [], "explanation": "Engineering contract only."}))])
    result = run_agent("Controlled plumbing only", ["plumbing.csv"], ModelConfig(max_model_calls=2),
                       root=tmp_path, model=model, variant="V", experiment_options=options)
    assert result["status"] == "completed" and result["mode"] == "contract_test"
    assert [tools for _, tools in model.requests] == [True, False]
    assert result["iteration_profile"]["finalize_last_call"] is True
    events = AuditStore(tmp_path / "isolated/audit.sqlite3").events(result["task_id"])
    original = next(e for e in events if e["event_type"] == "tool")["result"]
    projected = next(e for e in events if e["event_type"] == "context_projection")["result"]
    assert "text" in original and "text" not in projected["supplied_model_content"]
    request = [e for e in events if e["event_type"] == "model_input"][-1]["result"]
    assert request["tools_enabled"] is False


def test_provider_ignoring_final_no_tools_does_not_execute_extra_call(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    model = PlumbingModel([read_response(), read_response()])
    result = run_agent("Controlled plumbing only", ["plumbing.csv"], ModelConfig(max_model_calls=2),
                       root=tmp_path, model=model, variant="V", experiment_options=options)
    assert result["termination_reason"] == "tools_returned_during_final_request"
    assert result["tool_calls"] == 1 and result["report"] is None


def test_v2_request_uses_lossless_refs_and_real_final_prediction(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    options["context_mode"] = "compact_v2"
    model = PlumbingModel([read_response(), AIMessage(content=json.dumps({
        "prediction": "insufficient_evidence", "evidence_ids": [], "explanation": "Engineering contract only."}))])
    result = run_agent("Controlled plumbing only", ["plumbing.csv"], ModelConfig(max_model_calls=2),
                       root=tmp_path, model=model, variant="V", experiment_options=options)
    assert result["status"] == "completed" and result["iteration_profile"]["context_mode"] == "compact_v2"
    assert "evidence_ref" in model.requests[-1][0][-2].content


def test_early_finalization_uses_third_real_request_even_with_five_call_cap(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    options["finalize_after_calls"] = 2
    model = PlumbingModel([read_response(), read_response(), AIMessage(content=json.dumps({
        "prediction": "insufficient_evidence", "evidence_ids": [], "explanation": "Engineering contract only."}))])
    result = run_agent("Controlled plumbing only", ["plumbing.csv"], ModelConfig(max_model_calls=5),
                       root=tmp_path, model=model, variant="V", experiment_options=options)
    assert result["status"] == "completed" and result["model_calls"] == 3
    assert [enabled for _, enabled in model.requests] == [True, True, False]
    assert result["iteration_profile"]["finalize_after_calls"] == 2
