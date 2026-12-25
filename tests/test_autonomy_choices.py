from datetime import timedelta
import json
import threading
import pytest

from artificial_life.personas import resolve_workspace
from artificial_life.plugin import load_agent
from artificial_life.lifecycle import Lifecycle
from artificial_life.host import execution_prompt, result_schema, validate_result
from test_lifecycle import fixture, MockHost


def test_continuous_completes_without_clock_advance_or_changing_heartbeat(tmp_path):
    service, life, clock = fixture(tmp_path)
    interval = service.agent.runtime.config.heartbeat_interval
    service.call("lifecycle_mode", {"mode": "continuous"})
    for _ in range(3):
        life.tick()
    assert all(a.status == "completed" for a in service.agent.activities.all())
    assert service.agent.runtime.config.heartbeat_interval == interval
    resumed = Lifecycle(service, MockHost())
    assert resumed.state["mode"] == "continuous"
    service.call("lifecycle_control", {"action": "pause"})
    count = len(resumed.host.calls)
    resumed.tick()
    assert len(resumed.host.calls) == count


def test_switch_preserves_retry_due_time(tmp_path):
    service, life, clock = fixture(tmp_path)
    life.save(phase="retrying", next_wake_at=(clock.now()+timedelta(seconds=60)).isoformat())
    due = life.state["next_wake_at"]
    life.set_mode("continuous")
    assert life.state["next_wake_at"] == due
    life.tick()
    assert not life.host.calls


def test_continuous_self_wakes_without_scheduler_pulses(tmp_path):
    done = threading.Event()
    class BoundedHost(MockHost):
        def run(self, request, cancel):
            result = super().run(request, cancel)
            if len(self.calls) == 3:
                life.stop_event.set()
                done.set()
            return result
    service, life, _ = fixture(tmp_path, BoundedHost())
    life.set_mode("continuous")
    thread = threading.Thread(target=life.run)
    thread.start()
    assert done.wait(5)
    thread.join(5)
    assert not thread.is_alive()
    assert len(list((tmp_path / "works/autonomous").glob("*.md"))) == 2


def test_switch_releases_generated_cadence_wait(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.tick(); life.tick()
    life.set_mode("continuous")
    life.tick()
    assert all(a.status == "completed" for a in service.agent.activities.all())


def test_absence_of_discovery_does_not_generate_activity(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.set_mode("continuous")
    life.tick(); life.tick(); life.tick()
    assert len(service.agent.activities.all()) == 3


def test_invalid_proposal_is_rejected_before_artifact_commit(tmp_path):
    class Invalid(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "work":
                return {"body": "不得保存", "discoveries": [{"name": "x", "goal": "y", "steps": []}]}
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Invalid())
    life.tick()
    before = len(service.agent.activities.all())
    with pytest.raises(ValueError):
        life.tick()
    assert not list((tmp_path / "works/autonomous").glob("*.md"))
    assert len(service.agent.activities.all()) == before


def test_persona_workspace_isolation_and_reopen(tmp_path):
    a = resolve_workspace(tmp_path, "a", "用户指定身份甲")
    b = resolve_workspace(tmp_path, "b", "用户指定身份乙")
    aa, bb = load_agent(a, harness=True), load_agent(b, harness=True)
    aa.raw.user.append(text="仅存在甲的记忆", conversation_id="test", recorded_at=aa.clock.now(), kind="message", role="user")
    assert aa.runtime.config.persona == "用户指定身份甲"
    assert bb.runtime.config.persona == "用户指定身份乙"
    assert not bb.raw.user.records()
    assert resolve_workspace(tmp_path, "a") == a
    with pytest.raises(ValueError):
        resolve_workspace(tmp_path, "a", "不同身份")
    assert aa.build_self_context().base["core_memory"]["Identity"] == "用户指定身份甲"


@pytest.mark.parametrize("key", ["../escape", "CON", "a/b", "", "a b"])
def test_invalid_persona_ids(tmp_path, key):
    with pytest.raises(ValueError):
        resolve_workspace(tmp_path, key, "identity")


def test_schema_and_prompt_have_no_fixed_profession_or_exploration_pipeline():
    request = {"kind": "work", "allow_discovery": True}
    schema = result_schema(request)
    assert schema["properties"]["discoveries"]["items"]["properties"]["steps"]["minItems"] == 1
    assert "轻小说作家" not in execution_prompt(request)
    assert "好奇宝宝" not in execution_prompt(request)
    assert "没有必经流程" in execution_prompt(request)
    assert validate_result(dict(name="", goal="", steps=[], body="事实", reply=""), request)["discoveries"] == []
