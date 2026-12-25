"""Acceptance must reject missing evidence, not just a healthy daemon."""
import json
import runpy
import time
from pathlib import Path

import pytest


harness = runpy.run_path(str(Path(__file__).parents[1] / "scripts/verify_endurance.py"))
Trial, valid_note = harness["Trial"], harness["valid_note"]


def test_raw_and_timeline_are_both_in_restart_evidence(tmp_path):
    trial = Trial("api", tmp_path, tmp_path / "api.json", 90)
    for relative in ("timeline/2026/events.jsonl", "memory/user_raw_dialogue.jsonl", "memory/agent_raw_dialogue.jsonl"):
        path = trial.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'{"original":true}\n')
    snapshot = trial.files()
    assert len(snapshot) == 3
    raw = trial.root / "memory/user_raw_dialogue.jsonl"
    raw.write_bytes(b'{"rewritten":true}\n')
    assert not all(p.read_bytes().startswith(data) for p, data in snapshot.items())


@pytest.mark.parametrize("title,body,expected", [
    ("# 《晴雨灯》", "出门前记得带伞。" + "雨" * 80, True),
    ("晴雨灯", "出门前记得带伞。" + "雨" * 200, False),
    ("晴雨灯", "出门前记得带伞。", False),
    ("别的标题", "出门前记得带伞。" + "雨" * 80, False),
    ("晴雨灯", "雨" * 100, False),
])
def test_final_note_requires_actual_requested_content(title, body, expected):
    assert valid_note(title + "\n\n" + body) is expected


def test_healthy_empty_instance_cannot_pass_endurance(tmp_path):
    trial = Trial("api", tmp_path, tmp_path / "api.json", 90)
    responses = {
        "state": {"pending_turns": [], "activities": [], "schedule": []},
        "structure_get": {"heartbeat": {"recent": []}, "memory_tree": {"activity": [], "temporal": []}, "activity_tree": [], "schedule_tree": []},
        "dialogue_history": {"records": []},
        "health": {"lifecycle": {"last_error": None}},
    }
    trial.call = lambda name, **arguments: responses[name]
    trial.evaluate(time.monotonic() - 5401, set(), {})
    assert trial.report["status"] == "failed"
    for check in ("all_actions", "three_replies", "model_adopted_user_need", "autonomous_complete", "final_user_note", "artifact_hashes", "history_append_only"):
        assert trial.report["checks"][check] is False
    assert trial.report["user_acceptance"] == "pending"


def test_fixed_scenario_has_no_business_progress_polling(tmp_path, monkeypatch):
    trial = Trial("api", tmp_path, tmp_path / "unused.json", 90)
    seconds, calls, deadlines = [0.0], [], []
    monkeypatch.setattr(harness["time"], "monotonic", lambda: seconds[0])
    class Process:
        pid = 1
    class Log:
        def close(self): pass
    def launch():
        trial.process, trial.log = Process(), Log()
    def wait_until(started, deadline):
        deadlines.append(deadline)
        seconds[0] = started + deadline
    responses = {
        "state": {"pending_turns": [], "activities": [], "schedule": []},
        "structure_get": {"heartbeat": {"recent": []}, "memory_tree": {"activity": [], "temporal": []}, "activity_tree": [], "schedule_tree": []},
        "dialogue_history": {"records": []},
        "health": {"lifecycle": {"next_wake_at": "same-due", "last_error": None}},
    }
    def call(name, **arguments):
        calls.append((seconds[0], name))
        return responses.get(name, {})
    trial.launch, trial.stop, trial.terminate = launch, lambda: None, lambda: None
    trial.wait_until, trial.call = wait_until, call
    trial.run()
    assert deadlines == [600, 1500, 2100, 2160, 2700, 5400]
    assert [at for at, name in calls if name == "state"] == [5400]
    assert [at for at, name in calls if name == "structure_get"] == [5400]
    assert [at for at, name in calls if name == "dialogue_history"] == [5400]
    assert [at for at, name in calls if name == "health"] == [2700, 2700, 5400]
    assert (tmp_path / "api-final-bundle.json").is_file()


def test_offline_recheck_cannot_invoke_model_or_network(tmp_path, monkeypatch):
    trial = Trial("api", tmp_path, tmp_path / "unused.json", 90)
    bundle = {"state": {"pending_turns": [], "activities": [], "schedule": []},
              "snapshot": {"heartbeat": {"recent": []}, "memory_tree": {"activity": [], "temporal": []}, "activity_tree": [], "schedule_tree": []},
              "history": [], "health": {"lifecycle": {"last_error": None}},
              "actions": [], "receipts": {}, "elapsed_seconds": 5400}
    def forbidden(*args, **kwargs):
        pytest.fail("Offline artifact acceptance attempted model/network execution")
    monkeypatch.setattr(harness["subprocess"], "Popen", forbidden)
    monkeypatch.setattr(harness["urllib"].request, "build_opener", forbidden)
    result = harness["evaluate_artifacts"](trial.root, bundle)
    assert result["status"] == "failed"
    assert result["user_acceptance"] == "pending"
