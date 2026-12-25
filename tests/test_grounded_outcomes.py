import json
import sys
import pytest
from test_lifecycle import fixture, MockHost
from artificial_life.research_adapter import calculate
from artificial_life.activity_plugins import ActivityPlugins
from artificial_life.storage import atomic_write_json


class OutcomeHost(MockHost):
    def __init__(self, outcome):
        super().__init__()
        self.outcome = outcome

    def run(self, request, cancel):
        if request["kind"] == "work":
            return {"body": "真实记录的文档；不代表现场验证。", "outcome": self.outcome}
        return super().run(request, cancel)


def outcome(status="completed", kind="design", reason="", evidence_refs=None):
    return dict(status=status, kind=kind, reason=reason, evidence_refs=evidence_refs or [])


def test_unbacked_observation_is_rejected_before_artifact_or_completion(tmp_path):
    service, life, _ = fixture(tmp_path, OutcomeHost(outcome(kind="observation")))
    life.tick()
    with pytest.raises(ValueError, match="receipt"):
        life.tick()
    assert not list((tmp_path / "works/autonomous").glob("*.md"))
    assert not any(a.status == "completed" for a in service.agent.activities.all())


def test_design_is_allowed_without_access_to_a_physical_scene(tmp_path):
    service, life, _ = fixture(tmp_path, OutcomeHost(outcome()))
    life.tick(); life.tick()
    records = [e for e in service.agent.runtime.timeline.events() if e.event_type == "lifecycle.artifact_committed"]
    assert records[0].payload["outcome"]["kind"] == "design"
    assert life.host.calls[0]["context"]["base"]["environment"]["ambient_physical_scene"] is None


def test_blocked_work_and_parent_never_become_completed(tmp_path):
    service, life, _ = fixture(tmp_path, OutcomeHost(outcome(status="blocked", kind="observation", reason="没有现场输入")))
    life.set_mode("continuous")
    life.tick(); life.tick(); life.tick()
    assert all(a.status == "cancelled" for a in service.agent.activities.all())
    assert not service.agent.runtime.state.completed_goal_ids
    assert all(g.status.value == "blocked" for g in service.agent.runtime.goals.all() if g.id != "lifecycle-planning")
    assert all(b.status.value == "cancelled" for b in service.agent.runtime.schedule.all() if not b.metadata.get("lifecycle_control"))
    assert not any(e.event_type == "activity.completed" for e in service.agent.runtime.timeline.events())
    life.tick()  # A new model-owned decision is possible; no retry of blocked work.
    assert life.host.calls[-1]["kind"] == "plan"


@pytest.mark.parametrize("refs", [["plugin:invented"], ["file:invented"], [3]])
def test_unknown_evidence_is_not_accepted(tmp_path, refs):
    _, life, _ = fixture(tmp_path)
    with pytest.raises(ValueError):
        life._validate_outcome(outcome(evidence_refs=refs), {"available_evidence_refs": []})


def test_existing_memory_and_committed_artifacts_are_valid_analysis_sources(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.tick(); life.tick()
    artifact = next((tmp_path / "works/autonomous").glob("*.md"))
    activity = next(a for a in service.agent.activities.all() if not a.children)
    raw = service.agent.raw.agent.records()[0]
    refs = ["activity:"+activity.activity_id, "raw:agent:"+raw.record_id,
            "raw:agent:"+raw.record_id+"-"+service.agent.raw.agent.records()[-1].record_id,
            str(artifact.relative_to(tmp_path)).replace("/", "\\")]
    value = outcome(kind="analysis", evidence_refs=refs)
    assert life._validate_outcome(value, {"available_evidence_refs": []}) == value
    assert life._evidence_exists(str(artifact.relative_to(tmp_path).with_suffix("")))
    with pytest.raises(ValueError, match="receipt"):
        life._validate_outcome(outcome(kind="observation", evidence_refs=refs), {})
    artifact.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError):
        life._validate_outcome(value, {})


def test_declaring_unknown_or_external_reference_does_not_make_it_valid(tmp_path):
    _, life, _ = fixture(tmp_path)
    for ref in ("activity:invented", "raw:agent:invented", "../outside.md", "plugin:../../outside"):
        with pytest.raises(ValueError):
            life._validate_outcome(outcome(evidence_refs=[ref]), {"available_evidence_refs": [ref]})


def test_historical_timeline_fact_is_valid_but_not_an_observation_receipt(tmp_path):
    service, life, _ = fixture(tmp_path)
    event = service.agent.runtime.timeline.events()[0]
    ref = "timeline:" + event.id
    assert life._validate_outcome(outcome(kind="analysis", evidence_refs=[ref]), {})["evidence_refs"] == [ref]
    with pytest.raises(ValueError, match="receipt"):
        life._validate_outcome(outcome(kind="observation", evidence_refs=[ref]), {})
    with pytest.raises(ValueError):
        life._validate_outcome(outcome(evidence_refs=["timeline:invented"]), {})


def test_invalid_model_reference_is_repaired_with_bounded_feedback(tmp_path):
    class RepairHost(MockHost):
        def run(self, request, cancel):
            if request["kind"] != "work":
                return super().run(request, cancel)
            self.calls.append(request)
            ref = "activity:" + request["activity"]["id"] if request.get("validation_feedback") else "activity:invented"
            return {"body":"保存确定性协议纠错结果。", "outcome":outcome(kind="analysis", evidence_refs=[ref])}
    service, life, _ = fixture(tmp_path, RepairHost())
    life.tick(); life.tick()
    events = service.agent.runtime.timeline.events()
    assert sum(e.event_type == "lifecycle.proposal_rejected" for e in events) == 1
    assert sum(e.event_type == "lifecycle.proposal_repaired" for e in events) == 1
    assert not any(e.event_type == "lifecycle.step_failed" for e in events)
    artifact = next(e.payload for e in events if e.event_type == "lifecycle.artifact_committed")
    assert artifact["outcome"]["evidence_refs"] == ["activity:"+artifact["activity_id"]]


def test_protocol_correction_has_a_fixed_attempt_limit(tmp_path):
    service, life, _ = fixture(tmp_path, OutcomeHost(outcome(kind="analysis", evidence_refs=["activity:invented"])))
    life.tick()
    with pytest.raises(ValueError, match="Unknown work evidence"):
        life.tick()
    assert sum(e.event_type == "lifecycle.proposal_rejected" for e in service.agent.runtime.timeline.events()) == 3
    assert not list((tmp_path / "works/autonomous").glob("*.md"))


def test_stopping_executor_closes_active_segment_without_completing_work(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.tick()
    leaf = next(a for a in service.agent.activities.all() if not a.children)
    service.activity_start(leaf.activity_id)
    life.stop_event.set()
    life.run()
    stopped = service.agent.activities.get(leaf.activity_id)
    assert stopped.status == "interrupted"
    assert stopped.execution_segments[-1].status == "interrupted"
    assert service.agent.runtime.state.active_activity_id is None
    assert not any(e.event_type == "activity.completed" for e in service.agent.runtime.timeline.events())


def test_failed_tool_and_missing_dependency_allow_later_planning(tmp_path):
    class ToolHost(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "plan":
                return {"name": "工具失败夹具", "goal": "保存失败而不是伪造成功", "steps": ["首次调用", "依赖调用"],
                        "plugin_actions": [{"step": n, "capability": "fixture_fail", "arguments_json": "{}", "input_from_step": n-1}
                                           for n in (1, 2)]}
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, ToolHost())
    atomic_write_json(tmp_path / "config/activity-plugins.json", {"version": 1, "plugins": [
        {"id": "fixture_fail", "description": "显式离线失败夹具", "read_only": True, "accepts_input": True,
         "command": [sys.executable, "-c", "raise SystemExit(1)"], "arguments": {}, "timeout": 2}]})
    life.plugins = ActivityPlugins(tmp_path)
    life.set_mode("continuous")
    life.tick(); life.tick(); life.tick()
    assert all(a.status == "cancelled" for a in service.agent.activities.all())
    assert len([e for e in service.agent.runtime.timeline.events() if e.event_type == "lifecycle.work_blocked"]) == 2
    assert not any(e.event_type == "activity.completed" for e in service.agent.runtime.timeline.events())
    assert not service.agent.runtime.state.completed_goal_ids


@pytest.mark.parametrize("expression, expected", [("2+3*4", 14), ("sqrt(81)", 9), ("(1+0.05)**10", 1.05**10)])
def test_real_bounded_calculation(expression, expected):
    assert calculate(expression)["value"] == pytest.approx(expected)


@pytest.mark.parametrize("expression", ["__import__('os')", "().__class__", "10**10000", "True", "[x for x in range(10)]"])
def test_calculation_rejects_non_numeric_execution(expression):
    with pytest.raises(ValueError):
        calculate(expression)
