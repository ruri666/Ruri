"""Continuous engagement uses actual model-owned activities, never fake busy work."""
from datetime import timedelta

import pytest

from artificial_life.engagement import planning_decision
from artificial_life.lifecycle import Lifecycle
from artificial_life.storage import read_json
from test_lifecycle import fixture, MockHost


def test_legacy_rest_is_cancelled_and_replans_without_completing_it(tmp_path):
    service, life, clock = fixture(tmp_path)
    cycle = life._apply_plan({"name": "旧休息", "steps": ["计时"]})
    activity_id = cycle + "-1"
    service.activity_start(activity_id)
    now = clock.now().isoformat()
    due = (clock.now() + timedelta(seconds=120)).isoformat()
    life.save(enabled=False, phase="resting", next_wake_at=due,
              timed_rest={"activity_id": activity_id, "started_at": now, "ends_at": due})
    restored = Lifecycle(service, MockHost(), mode="continuous")
    assert not restored.state["enabled"]
    assert restored.state["timed_rest"] is None and restored.state["needs_replan"]
    assert service.agent.activities.get(activity_id).status == "cancelled"
    assert not any(e.event_type == "lifecycle.rest_completed" for e in service.agent.runtime.timeline.events())
    service.call("lifecycle_control", {"action": "resume"})
    restored.tick()
    assert restored.host.calls[0]["kind"] == "plan"
    assert restored.host.calls[0]["engagement_contract"]["recovery_mode"] == "leisure"


def test_legacy_wait_is_migrated_without_resuming_pause(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.save(enabled=False, quiet_wait={"reason":"旧等待", "input_signature":"old"})
    before = service.agent.runtime.timeline.last_seq()
    restored = Lifecycle(service, MockHost(), mode="rhythm")
    assert not restored.state["enabled"] and restored.state["quiet_wait"] is None
    assert restored.state["needs_replan"]
    assert service.agent.runtime.timeline.last_seq() == before+1


def test_wait_proposal_is_saved_and_model_selects_real_activity(tmp_path):
    class Correcting(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "plan" and not request.get("planning_protocol_error"):
                self.calls.append(request)
                return {"planning_decision":{"action":"wait", "wait_seconds":3600, "reason":"没有新命令"}}
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Correcting())
    life.tick()
    assert len(life.host.calls) == 2
    assert service.agent.activities.all()
    assert list((tmp_path / "runtime/planning-proposals").glob("*/0-rejection.json"))
    assert not any(e.event_type == "lifecycle.wait_committed" for e in service.agent.runtime.timeline.events())


def test_repeated_invalid_proposals_fail_honestly_without_fake_activity(tmp_path):
    class Invalid(MockHost):
        def run(self, request, cancel):
            self.calls.append(request)
            return {"planning_decision":{"action":"wait", "wait_seconds":3600, "reason":"等用户"}}
    service, life, _ = fixture(tmp_path, Invalid())
    with pytest.raises(ValueError):
        life.tick()
    assert len(life.host.calls) == 2 and not service.agent.activities.all()
    assert not life.state.get("quiet_wait")


@pytest.mark.parametrize("duration", [0, 59, 120, 3601, True])
def test_rest_is_rejected_at_any_duration(duration):
    with pytest.raises(ValueError):
        planning_decision({"name":"休息", "planning_decision":{"action":"rest", "duration_seconds":duration, "reason":""}})
