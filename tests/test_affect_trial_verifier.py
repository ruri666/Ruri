"""Mutation checks for the fixed verifier, independent of model prose."""
import copy
import importlib
import hashlib
import json
from pathlib import Path
import pytest


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    trial = importlib.import_module("run_affect_trial")
    monkeypatch.setattr(trial, "BASE_VERIFY", lambda _: {"checks": {"baseline": True}, "metrics": {}})
    root = tmp_path / "root"
    (root / "timeline").mkdir(parents=True)
    (root / "memory").mkdir()
    def save(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")
    runner = tmp_path / "run_affect_trial.py"
    runner.write_text("fixed verifier fixture", encoding="utf-8")
    save(tmp_path / "protocol.json", {"duration_seconds":7200, "dispatch_tolerance_seconds":2,
          "extension_sha256":trial.base.digest(runner)})
    save(tmp_path / "process.json", {"started_at":"2026-10-28T00:00:00+00:00"})
    save(tmp_path / "final.json", {"root":str(root), "state":{"activities":[
        {"activity_id":"leisure-1", "parent_activity":"leisure"}]}})
    facts = []
    def event(kind, payload, second=0):
        facts.append({"seq":len(facts)+1, "event_type":kind, "payload":payload,
                      "occurred_at":f"2026-10-28T00:00:{second:02d}Z"})
    event("schedule.created", {"start_at":"2026-10-28T00:00:00Z", "end_at":"2026-10-28T02:00:00Z"})
    event("lifecycle.plan_committed", {"activity_root":"leisure", "discovery_source":{"activity_id":"work-1"},
          "activity_profile":{"mode":"leisure"}, "disposition":{"fatigue":.8}})
    event("lifecycle.artifact_committed", {"activity_id":"leisure-1", "sha256":"fixture"})
    event("affect.updated", {"activity_id":"leisure-1", "activity_profile":{"mode":"leisure"}, "blocked":False,
          "before":{"fatigue":.8,"mood_valence":0}, "after":{"fatigue":.7,"mood_valence":.1},
          "self_reported_experience":{"enjoyment":1}})
    event("lifecycle.plugin_completed", {"activity_id":"work-1","capability":"public_knowledge"})
    event("lifecycle.plugin_completed", {"activity_id":"leisure-1","capability":"local_game"})
    event("lifecycle.proactive_message", {"activity_id":"leisure-1","record_id":"message", "conversation_id":"default", "artifact_sha256":"fixture",
          "message_sha256":hashlib.sha256(b"hello").hexdigest()})
    event("lifecycle.step_completed", {}, 1)
    event("lifecycle.step_started", {}, 2)
    (root / "memory/agent_raw_dialogue.jsonl").write_text(json.dumps({"record_id":"message", "conversation_id":"default", "role":"agent", "text":"hello"})+"\n", encoding="utf-8")
    def persist(events):
        (root / "timeline/facts.jsonl").write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    persist(facts)
    return trial, tmp_path, root, facts, persist


def test_required_structural_phenomena_are_checked(saved):
    trial, directory, _, _, _ = saved
    assert trial.verify(directory)["agent_acceptance"] == "passed"


@pytest.mark.parametrize("missing,check", [
    ("lifecycle.proactive_message", "proactive_message_in_user_chat"),
    ("affect.updated", "model_reported_mood_changes"),
    ("lifecycle.plan_committed", "source_backed_free_extension"),
    ("lifecycle.plugin_completed", "real_leisure_execution"),
    ("schedule.created", "continuous_schedule_coverage")])
def test_missing_required_evidence_fails(saved, missing, check):
    trial, directory, _, facts, persist = saved
    persist([e for e in facts if e["event_type"] != missing])
    result = trial.verify(directory)
    assert result["agent_acceptance"] == "failed" and result["checks"][check] is False


def test_dispatch_gap_is_not_hidden_by_calendar_coverage(saved):
    trial, directory, _, facts, persist = saved
    events = copy.deepcopy(facts)
    events[-1]["occurred_at"] = "2026-10-28T00:00:10Z"
    persist(events)
    result = trial.verify(directory)
    assert result["checks"]["continuous_schedule_coverage"]
    assert not result["checks"]["no_idle_dispatch_gaps"]
    assert result["metrics"]["max_dispatch_seconds"] == 9
