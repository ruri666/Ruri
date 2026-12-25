from datetime import datetime, timedelta, timezone
import threading

from artificial_life import (
    FileTreeRetriever, MockLLMProvider, PersistentLifeAgent, RawMemory,
    TestClock, TextTree, TextTreeStore, TreeNode, HeartbeatRunner,
)


def test_unrelated_final_summary_does_not_hide_raw_evidence(tmp_path):
    raw = RawMemory(tmp_path)
    record = raw.user.append(
        recorded_at=datetime(2026, 10, 12, tzinfo=timezone.utc),
        kind="dialogue", role="user", text="audit_secret_7429",
        conversation_id="audit",
    )
    store = TextTreeStore(tmp_path / "conversation_memory.md", "conversation", "Conversation Memory")
    store.save(TextTree("conversation", "Conversation Memory", [
        TreeNode("unrelated", "unrelated", final_summary="other subject",
                 metadata={"summary_source_refs": ["unrelated_source"]}),
    ]))
    result = FileTreeRetriever(tmp_path, raw_memory=raw).retrieve(
        "audit_secret_7429", memory_type="conversation",
    )
    assert not result.summary_nodes
    assert result.raw_fallback
    assert [item.record_id for item in result.raw_records] == [record.record_id]


def test_restart_preserves_raw_prefix_and_does_not_duplicate_heartbeat(tmp_path):
    clock = TestClock(datetime(2026, 10, 12, 8, tzinfo=timezone.utc))
    agent = PersistentLifeAgent.initialize(tmp_path, clock=clock, provider=MockLLMProvider())
    agent.create_activity(activity_id="audit", name="audit")
    agent.start_activity("audit")
    agent.receive_user_message("audit_memory_7429", conversation_id="audit")
    clock.set(clock.now() + timedelta(minutes=30))
    agent.heartbeat()
    files = list((tmp_path / "timeline").rglob("*.jsonl")) + list((tmp_path / "memory").glob("raw/*.jsonl"))
    prefixes = {path: path.read_bytes() for path in files}
    count = len(agent.runtime.timeline.events())
    restarted = PersistentLifeAgent(tmp_path, clock=clock, provider=MockLLMProvider())
    assert restarted.heartbeat().heartbeat.no_op
    assert len(restarted.runtime.timeline.events()) == count
    assert restarted.activities.get("audit").status == "active"
    assert any(item.text == "audit_memory_7429" for item in restarted.raw.user.records())
    for path, prefix in prefixes.items():
        assert path.read_bytes().startswith(prefix)


def test_provider_outage_keeps_input_and_resumes_activity(tmp_path):
    class OfflineProvider(MockLLMProvider):
        def generate(self, *args, **kwargs):
            raise RuntimeError("audit provider outage")

    clock = TestClock(datetime(2026, 10, 12, 8, tzinfo=timezone.utc))
    agent = PersistentLifeAgent.initialize(tmp_path, clock=clock, provider=OfflineProvider())
    agent.create_activity(activity_id="audit", name="audit")
    agent.start_activity("audit")
    response = agent.respond_to_user("remember outage", conversation_id="audit")
    assert response.provider_error == "audit provider outage"
    assert response.resumed_activity_id is None
    assert agent.activities.get("audit").status == "active"
    assert any(item.record_id == response.user.record_id and item.text == "remember outage"
               for item in agent.raw.user.records())
    assert any(event.event_type == "dialogue.response_sent" for event in agent.runtime.timeline.events())


def test_restart_with_same_cadence_fires_overdue_timer(tmp_path):
    clock = TestClock(datetime(2026, 10, 12, 8, tzinfo=timezone.utc))
    agent = PersistentLifeAgent.initialize(tmp_path, clock=clock, provider=MockLLMProvider())
    due_at = agent.runtime.timer_store.load()["heartbeat"].due_at
    clock.set(clock.now() + timedelta(hours=3))
    restarted = PersistentLifeAgent(tmp_path, clock=clock, provider=MockLLMProvider())
    restarted.configure_heartbeat_interval(timedelta(minutes=30))
    assert restarted.runtime.timer_store.load()["heartbeat"].due_at == due_at
    results = restarted.run_due()
    assert len(results) == 1
    assert restarted.runtime.state.logical_time == clock.now()
    assert restarted.run_due() == []


def test_background_runner_advances_without_user_input(tmp_path):
    clock = TestClock(datetime(2026, 10, 12, 8, tzinfo=timezone.utc))
    agent = PersistentLifeAgent.initialize(tmp_path, clock=clock, provider=MockLLMProvider())
    fired = threading.Event()
    runner = HeartbeatRunner(agent, on_results=lambda results: fired.set())
    clock.set(clock.now() + timedelta(minutes=30))
    runner.start()
    try:
        assert fired.wait(5), "background thread did not execute the due heartbeat"
        assert agent.runtime.state.logical_time == clock.now()
        assert not agent.raw.user.records()
    finally:
        runner.stop()
    assert not runner.running
