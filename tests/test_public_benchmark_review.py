import pytest

from enterprise_agent.public_benchmark_review import approve_public_method


def test_missing_actual_human_action_cannot_publish(tmp_path):
    with pytest.raises(ValueError, match="confirmation"):
        approve_public_method(tmp_path, reviewer_display="", reason="controlled test only",
                              human_confirmed=False, authorization_basis="")
    assert not (tmp_path / "runtime").exists()
