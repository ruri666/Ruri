"""Fixed event-controlled acceptance. No live models or subjective grading."""
import threading
from datetime import timedelta

import pytest

from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import PluginService
from artificial_life import PersistentLifeAgent, MockLLMProvider, RandomEventEngine
from test_lifecycle import fixture, MockHost


def in_thread(function):
    errors = []
    def run():
        try: function()
        except Exception as exc: errors.append(exc)
    thread = threading.Thread(target=run)
    thread.start()
    return thread, errors


def test_blocked_dialogue_cannot_block_autonomous_completion(tmp_path):
    entered, release = threading.Event(), threading.Event()
    class Host(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "reply":
                entered.set()
                assert release.wait(5)
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Host())
    life.tick()
    turn = service.call("dialogue_begin", {"text":"边聊天边创作"})
    thread, errors = in_thread(life.dialogue.tick)
    try:
        assert entered.wait(5)
        assert service.state()["pending_turns"]
        life.tick()
        assert len(list((tmp_path/"works/autonomous").glob("*.md"))) == 1
        assert service._read_turn(turn["turn_id"])[1]["status"] == "pending"
    finally:
        release.set(); thread.join(5)
    assert not errors
    assert service._read_turn(turn["turn_id"])[1]["status"] == "committed"


def test_autonomous_pause_does_not_cancel_or_change_dialogue_state(tmp_path):
    entered, release = threading.Event(), threading.Event()
    class Host(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "reply":
                entered.set(); assert release.wait(5)
                assert not cancel.is_set()
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Host())
    service.call("dialogue_begin", {"text":"你好"})
    thread, errors = in_thread(life.dialogue.tick)
    try:
        assert entered.wait(5)
        service.call("lifecycle_control", {"action":"pause"})
        assert life.dialogue.state["phase"] == "replying"
        assert life.cancel is not life.dialogue.cancel
        life.tick()
        assert not service.agent.activities.all()
    finally:
        release.set(); thread.join(5)
    assert not errors
    assert life.state["phase"] == "paused"
    assert life.dialogue.state["phase"] == "waiting"


def test_failed_dialogue_does_not_block_autonomous_model_or_commit(tmp_path):
    class Host(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "reply": raise RuntimeError("fixture dialogue failure")
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Host())
    service.call("dialogue_begin", {"text":"保持pending"})
    with pytest.raises(RuntimeError): life.dialogue.tick()
    life.tick(); life.tick()
    assert service.state()["pending_turns"]
    assert len(list((tmp_path/"works/autonomous").glob("*.md"))) == 1


def test_dialogue_pause_and_cancel_never_change_autonomous_schedule(tmp_path):
    service, life, _ = fixture(tmp_path)
    service.call("dialogue_control", {"action":"pause"})
    turn = service.call("dialogue_begin", {"text":"独立暂停对话"})
    life.dialogue.tick()
    assert not life.host.calls
    life.tick(); life.tick()
    assert len(list((tmp_path/"works/autonomous").glob("*.md"))) == 1
    before = (tmp_path/"plans/schedule.json").read_bytes()
    service.call("dialogue_cancel", {"turn_id":turn["turn_id"]})
    assert (tmp_path/"plans/schedule.json").read_bytes() == before
    assert not life.cancel.is_set()
    service.call("dialogue_control", {"action":"resume"})
    service.call("dialogue_begin", {"text":"恢复对话"})
    life.dialogue.tick()
    assert life.host.calls[-1]["kind"] == "reply"
    assert (tmp_path/"plans/schedule.json").read_bytes() == before


def test_bidirectional_committed_context_and_conversation_isolation(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.tick()
    activity = next(a for a in service.agent.activities.all() if not a.children)
    service.call("activity_start", {"activity_id":activity.activity_id})
    turn = service.call("dialogue_begin", {"text":"采用灯塔场景", "conversation_id":"one"})
    assert not service.context_get("self")["base"]["recent_dialogue_updates"]
    statuses = turn["context"]["base"]["autonomous_activity_status"]
    assert any(a["activity_id"] == activity.activity_id and a["status"] == "active" for a in statuses)
    assert "activity_plan_snapshot" not in turn["context"]["working"]
    service.call("dialogue_commit", {"turn_id":turn["turn_id"],"reply":"理解了灯塔场景的建议"})
    bridge = service.context_get("self")["base"]["recent_dialogue_updates"]
    assert bridge[-1]["user_text"] == "采用灯塔场景"
    assert bridge[-1]["source_refs"] == [f"raw:user:{turn['user']['record_id']}", f"raw:agent:{service.dialogue_history('one')['records'][-1]['record_id']}"]
    other = service.context_get("user", "two")
    assert "recent_dialogue_updates" not in other["base"]
    assert "采用灯塔场景" not in str(other)
    # Raw prefixes survive bridge reads and restart, which must not suspend work.
    prefix = service.agent.raw.agent.path.read_bytes()
    restarted = PluginService(PersistentLifeAgent(tmp_path, clock=service.agent.clock, provider=MockLLMProvider()))
    restored = Lifecycle(restarted, MockHost(), interval=30)
    assert restarted.agent.activities.get(activity.activity_id).status == "active"
    assert restarted.context_get("self")["base"]["recent_dialogue_updates"][-1] == bridge[-1]
    assert service.agent.raw.agent.path.read_bytes().startswith(prefix)


def test_schedule_order_not_user_task_flag_decides_execution(tmp_path):
    service, life, clock = fixture(tmp_path)
    life._apply_plan(dict(name="模型先决定的活动", goal="先执行", steps=["先一", "先二"]))
    first = service.agent.activities.all()[0].activity_id
    clock.set(clock.now()+timedelta(seconds=2))
    life._apply_plan(dict(name="稍后的用户相关活动", goal="后执行", steps=["后一", "后二"]), user_task=True)
    life.tick()
    assert life.host.calls[-1]["activity"]["id"].startswith(first + "-")


def test_scheduler_heartbeat_wakes_only_when_due_without_calling_model(tmp_path):
    service, life, clock = fixture(tmp_path)
    life.tick(); life.tick()
    life.pulse.clear()
    count = len(life.host.calls)
    service.runner.run_once()
    assert not life.pulse.is_set()
    clock.set(clock.now()+timedelta(seconds=31))
    service.runner.run_once()
    assert life.pulse.is_set()
    assert len(life.host.calls) == count
    life.tick()
    assert len(life.host.calls) == count+1


def test_environment_events_cannot_pick_activity_in_host_mode(tmp_path):
    service, life, clock = fixture(tmp_path)
    service.agent.random_events = RandomEventEngine(seed=3, probability=1)
    before = len(service.agent.activities.all())
    clock.set(clock.now()+timedelta(minutes=30))
    result = service.agent.heartbeat()
    assert result.random_event and result.random_activity_id is None
    assert len(service.agent.activities.all()) == before
    life.tick()
    assert life.host.calls[-1]["kind"] == "plan"


def test_both_background_workers_run_without_preemption(tmp_path):
    work_entered, release, replied = threading.Event(), threading.Event(), threading.Event()
    class Host(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "work":
                work_entered.set(); assert release.wait(5)
                assert not cancel.is_set()
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Host())
    commit = service.dialogue_commit
    def observed_commit(*args, **kwargs):
        result = commit(*args, **kwargs)
        replied.set()
        return result
    service.dialogue_commit = observed_commit
    service.runner.start(); life.start()
    try:
        assert work_entered.wait(5)
        service.call("dialogue_begin", {"text":"两个通道真实线程"})
        assert replied.wait(5)
        assert life.state["phase"] == "working"
        assert not life.cancel.is_set()
    finally:
        release.set(); life.stop(); service.runner.stop()
    assert not life.thread.is_alive() and not life.dialogue.thread.is_alive()


@pytest.mark.parametrize("streaming", [False, True])
def test_direct_and_streaming_dialogue_release_autonomous_lock(tmp_path, streaming):
    entered, release, produced = threading.Event(), threading.Event(), threading.Event()
    class Provider(MockLLMProvider):
        def generate(self, *args, **kwargs):
            entered.set(); assert release.wait(5)
            return super().generate(*args, **kwargs)
    service, life, _ = fixture(tmp_path)
    service.agent.provider = Provider()
    reply, errors = in_thread(lambda: list(service.stream("独立流式", "direct")) if streaming
                              else service.call("dialogue_reply", {"text":"独立同步", "conversation_id":"direct"}))
    work = None
    work_errors = []
    try:
        assert entered.wait(5)
        def produce():
            life.tick(); life.tick(); produced.set()
        work, work_errors = in_thread(produce)
        assert produced.wait(4), "dialogue held the canonical lock during generation"
    finally:
        release.set(); reply.join(5)
        if work: work.join(5)
    assert not errors and not work_errors
    assert len(list((tmp_path/"works/autonomous").glob("*.md"))) == 1
