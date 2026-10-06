import json
import pytest
from langchain_core.messages import AIMessage
from enterprise_agent.agent import run_agent
from enterprise_agent.audit import AuditStore
from enterprise_agent.config import ModelConfig
from enterprise_agent.experience_input import validate_experience_packet
from test_public_context_agent import PlumbingModel, read_response, setup


def packet():
    return {
        "schema_version": "experience-packet-v1",
        "calling_mode": "program_prefetch",
        "review_state": "experimental_draft",
        "experiences": [
            {
                "experience_id": "controlled",
                "knowledge_id": "controlled",
                "version": 1,
                "representation": "reflection_text",
                "text": "Engineering sample only. Read the current original table.",
            }
        ],
        "boundary": "Unpublished engineering contract input, not a verified fact.",
    }


def test_packet_rejects_labels_and_overfull_input():
    p = packet()
    p["experiences"][0]["label"] = 1
    with pytest.raises(ValueError):
        validate_experience_packet(p)
    p = packet()
    p["experiences"] *= 2
    with pytest.raises(ValueError):
        validate_experience_packet(p)


def test_auxiliary_is_human_content_with_actual_provision(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    options["experience_packet"] = packet()
    model = PlumbingModel(
        [
            read_response(),
            AIMessage(
                content=json.dumps(
                    {
                        "prediction": "insufficient_evidence",
                        "evidence_ids": [],
                        "explanation": "Engineering contract only.",
                    }
                )
            ),
        ]
    )
    result = run_agent(
        "Controlled input",
        ["plumbing.csv"],
        ModelConfig(max_model_calls=2),
        root=tmp_path,
        model=model,
        variant="V",
        experiment_options=options,
    )
    assert result["mode"] == "contract_test" and result["experience"]["provided_to_invocation"]
    requests = model.requests[0][0]
    assert requests[0].type == "system" and "controlled" not in requests[0].content
    assert any(m.type == "human" and "controlled" in m.content for m in requests)
    events = AuditStore(options["runtime_dir"] / "audit.sqlite3").events(result["task_id"])
    assert sum(e["event_type"] == "experience_provision" for e in events) == 1
