"""Reproduce comparisons from saved live records. No model or label loading."""
import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from enterprise_agent.config import PROJECT_ROOT
from enterprise_agent.public_benchmark_experiment import paired_transitions
from enterprise_agent.research_experiment import write_new


def build_comparison(base):
    rounds = {}
    for name in ("dev-autonomous-v1", "dev-prefetch-v1", "final-test-v1"):
        rounds[name] = json.loads((base / name / "summary.public.json").read_text(encoding="utf-8"))
    records = [dict(row, round_id=name) for name, data in rounds.items() for row in data["records"]]

    def group(name, key):
        return [r for r in rounds[name]["records"] if r["group"] == key]

    pairs = {
        "dev_V_vs_K_autonomous": paired_transitions(group("dev-autonomous-v1", "V"),
                                                    group("dev-autonomous-v1", "K_A")),
        "dev_V_vs_K_prefetch": paired_transitions(group("dev-autonomous-v1", "V"),
                                                  group("dev-prefetch-v1", "K_P")),
        "dev_K_autonomous_vs_prefetch": paired_transitions(group("dev-autonomous-v1", "K_A"),
                                                            group("dev-prefetch-v1", "K_P")),
        "test_V_vs_K_prefetch": paired_transitions(group("final-test-v1", "V"),
                                                   group("final-test-v1", "K_P")),
    }
    observations = []
    tool_errors = []
    for row in records:
        events = row["actual_events"]
        usage = row.get("knowledge_usage_v3", {})
        observations.append({
            "sample_id": row["sample_id"], "group": row["group"], "round_id": row["round_id"],
            "task_id": row["result"]["task_id"], "session_id": row["result"]["session_id"],
            "status": row["result"]["status"], "termination_reason": row["result"].get("termination_reason"),
            "valid_prediction": bool(row["score"]["prediction_coverage"]),
            "query_event_ids": [e["event_id"] for e in events if e["event_type"] == "knowledge_query"],
            "provision_event_ids": [e["event_id"] for e in events if e["event_type"] == "knowledge_provision"],
            "knowledge_outcome": usage.get("outcome", "not_enabled"),
            "provided_versions": usage.get("provided_versions", []),
            "method_steps": [{"knowledge_id": c["knowledge_id"], "version": c["knowledge_version"],
                              "coverage": c["coverage"], "steps": c["steps"],
                              "outcome": c["outcome"]} for c in usage.get("cards", [])],
        })
        for event in events:
            value = event.get("result")
            if event["event_type"] == "tool" and (event.get("error") or
                                                  isinstance(value, dict) and value.get("ok") is False):
                tool_errors.append({"round_id": row["round_id"], "group": row["group"],
                                    "sample_id": row["sample_id"], "task_id": row["result"]["task_id"],
                                    "event_id": event["event_id"], "tool": event["name"],
                                    "arguments": event["arguments"],
                                    "error": event.get("error") or value.get("error")})
    return {
        "schema_version": "pb-v1-comparison-v1", "created_at": datetime.now(timezone.utc).isoformat(),
        "inputs": [f"{name}/summary.public.json" for name in rounds],
        "boundary": "Offline analysis of saved real model runs; no new predictions or labels generated",
        "round_metrics": {name: data["by_group"] for name, data in rounds.items()},
        "paired": pairs, "observations": observations, "tool_errors": tool_errors,
        "totals": {
            "agent_runs": len(records), "live_runs": sum(r["score"]["actual_live_execution"] for r in records),
            "model_calls": sum(r["result"]["model_calls"] for r in records),
            "agent_tool_calls": sum(r["result"]["tool_calls"] for r in records),
            "provider_reported_tokens": sum(r["result"]["token_usage"]["total_tokens"] for r in records),
            "elapsed_seconds_sum": round(sum(r["result"]["elapsed_seconds"] for r in records), 3),
            "valid_final_predictions": sum(r["score"]["prediction_coverage"] for r in records),
            "termination_counts": dict(Counter(r["result"]["termination_reason"] for r in records)),
            "additional_program_prefetch_queries": sum(r.get("knowledge_usage_v3", {}).get(
                "program_prefetch_queries", 0) for r in records),
            "model_provided_tasks": sum(bool(r.get("knowledge_usage_v3", {}).get("provided_cards"))
                                        for r in records),
            "monetary_cost": None,
        },
        "metric_coverage": {
            "official_binary_pipeline": {"denominator": len(records), "scored": len(records),
                                         "failed_run_policy": "Included as incorrect"},
            "semantic_accuracy_of_valid_answers": {"denominator": 0, "value": None},
            "method_adoption_independent_review": {"denominator": 6, "scored": 0, "pending": 6},
            "semantic_citation_support": {"denominator": len(records), "scored": 0,
                                          "reason": "No valid final reports; no independent semantic citation review"},
            "evidence_recall": {"value": None, "reason": "Official TabFact has no row-support gold labels"},
            "correct_abstention": {"value": None, "reason": "Binary TabFact has no official NEI category"},
            "financial_unit_period_metric": {"value": None, "reason": "Not generic TabFact fields"},
        },
        "analysis": {
            "observed": [
                "All 16 live runs stopped at explicit budgets before a valid final prediction.",
                "Autonomous K queried in 1/4 dev tasks; this query was too late for model provision.",
                "Program prefetch actually queried and provided the published version in 4/4 dev and 2/2 test tasks.",
                "Repeated full-table/tool evidence appears in growing request context; conservative admission reservation rejected next calls.",
                "Unsupported compare_row_ids operations were rejected, not silently executed.",
                "A dev task supplied different year equalities together to an AND filter; the tool did not interpret them as OR.",
            ],
            "hypotheses_not_proven": [
                "Source-linked compact tool results may reduce repeated evidence tokens without losing inspectable raw records.",
                "Remaining-budget feedback and explicit finalization guidance may improve completion.",
                "A method draft defining named compare operations and numeric-cell limits may reduce interface errors.",
            ],
            "retention_decision": "Keep program_prefetch as explicit delivery mechanism; do not claim accuracy or efficiency gain.",
            "unimplemented_next_iteration": "Context/result compaction and tool-contract improvements need a new version and fresh development data.",
            "cost_boundary": "Lower observed calls/time may reflect earlier budget stops; no successful-task efficiency conclusion.",
            "causal_effect": "Not established; no improvement in valid final answer coverage or paired pipeline scores.",
            "repeats": "Not run: 16 Agent-run authorization exhausted.",
            "source_update": "Existing simulated engineering checks preserved separately; no public source-update benchmark claim.",
            "human_cost": "Actual publication approval recorded; review/design/maintenance hours not measured.",
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--version", default="pb-v1")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    base = args.root / "artifacts/public_benchmark" / args.version
    output = args.output or base / "comparison.public.json"
    result = build_comparison(base)
    write_new(output, result)
    print(json.dumps({"output": str(output), "totals": result["totals"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
