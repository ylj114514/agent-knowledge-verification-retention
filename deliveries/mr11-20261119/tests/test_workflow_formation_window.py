from datetime import datetime
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def module():
    path = Path(__file__).resolve().parents[1] / "scripts/run_memory_research_v11_formation.py"
    spec = importlib.util.spec_from_file_location("mr11_formation_window", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


@pytest.mark.parametrize("date", ["2026-11-18", "2026-11-20", "2026-11-21", "2026-11-22"])
def test_daily_authorization_including_weekend(module, date):
    assert module.window_timeout("task", datetime.fromisoformat(date + "T18:10:00+08:00")) == 45


@pytest.mark.parametrize("time", ["08:30:00", "18:09:59", "20:30:00", "21:00:00"])
def test_no_new_batch_outside_window(module, time):
    assert module.window_timeout("task", datetime.fromisoformat("2026-11-18T" + time + "+08:00")) == 0


@pytest.mark.parametrize("time,expected", [("20:39:59", 45), ("20:40:00", 0), ("20:45:00", 0)])
def test_request_deadline_includes_retries(module, time, expected):
    assert module.window_timeout("request", datetime.fromisoformat("2026-11-18T" + time + "+08:00")) == expected


def test_timezone_is_converted_and_naive_rejected(module):
    assert module.window_timeout("task", datetime.fromisoformat("2026-11-18T10:10:00+00:00")) == 45
    with pytest.raises(ValueError):
        module.window_timeout("task", datetime(2026, 11, 18, 18, 10))
    with pytest.raises(ValueError):
        module.window_timeout("unsupported")
