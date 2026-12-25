from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from artificial_life import (
    Goal,
    GoalLevel,
    HeartbeatRunner,
    MockLLMProvider,
    PersistentLifeAgent,
    RuntimeConfig,
    ScheduleBlock,
    StateMode,
    TestClock,
)


UTC = timezone.utc


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 18, hour, minute, tzinfo=UTC)


def writer_plan() -> tuple[list[Goal], list[ScheduleBlock]]:
    large = Goal("large", GoalLevel.LARGE, "完成长篇")
    medium = Goal("medium", GoalLevel.MEDIUM, "完成本周章节", parent_id="large")
    small = Goal("small", GoalLevel.SMALL, "今天上午写 2000 字", parent_id="medium", target_units=2000)
    block = ScheduleBlock(
        "writing",
        "small",
        at(9),
        at(12),
        activity_type="writing",
        target_units=2000,
        units_per_hour=1000,
    )
    return [large, medium, small], [block]


def test_dialogue_never_pauses_or_advances_scheduled_activity(tmp_path: Path):
    clock = TestClock(at(8))
    goals, schedule = writer_plan()
    agent = PersistentLifeAgent.initialize(tmp_path / "agent", goals=goals, schedule=schedule, clock=clock, provider=MockLLMProvider())
    agent.heartbeat(at(9))

    response = agent.respond_to_user("你好，今天写得怎么样？", conversation_id="chat", at=at(9, 30))

    assert response.interrupted_activity_id is None
    assert response.resumed_activity_id is None
    assert agent.runtime.state.mode is StateMode.WORKING
    events = agent.runtime.timeline.events()
    kinds = [event.event_type for event in events]
    assert "dialogue.message_received" in kinds
    assert "dialogue.response_sent" in kinds
    assert "dialogue.activity_interrupted" not in kinds
    assert "dialogue.activity_resumed" not in kinds
    assert agent.runtime.activities["act_writing_20260818T090000"].progress_units == 0
    # The planned block remains untouched; only execution facts were appended.
    assert agent.runtime.schedule.get("writing").start_at == at(9)
    assert agent.runtime.schedule.get("writing").end_at == at(12)


def test_dialogue_checkpoint_recovers_after_restart(tmp_path: Path):
    clock = TestClock(at(8))
    agent = PersistentLifeAgent.initialize(tmp_path / "agent", clock=clock, provider=MockLLMProvider())
    agent.create_activity(activity_id="scene", name="写场景")
    agent.start_activity("scene", at(8))
    checkpoint = agent._checkpoint_for_dialogue("chat", at(8, 1))
    assert checkpoint and checkpoint["status"] == "interrupted"
    assert agent.activities.get("scene").status == "interrupted"

    restarted = PersistentLifeAgent(tmp_path / "agent", clock=clock, provider=MockLLMProvider())

    assert restarted.activities.get("scene").status == "active"
    assert restarted.runtime.state.active_activity_id == "scene"
    assert any(event.event_type == "dialogue.activity_resumed" for event in restarted.runtime.timeline.events())


def test_runner_uses_persisted_timer_and_full_facade(tmp_path: Path):
    clock = TestClock(at(8))
    agent = PersistentLifeAgent.initialize(
        tmp_path / "agent",
        clock=clock,
        config=RuntimeConfig(heartbeat_interval=timedelta(minutes=1)),
        provider=MockLLMProvider(),
    )
    runner = HeartbeatRunner(agent)
    assert runner.run_once() == []
    clock.set(at(8, 1))
    results = runner.run_once()
    assert len(results) == 1
    assert results[0].heartbeat.heartbeat_id
    assert any("Timeline heartbeat.completed" in record.text for record in agent.raw.agent.records())


def test_default_heartbeat_interval_is_thirty_minutes(tmp_path: Path):
    clock = TestClock(at(8))
    agent = PersistentLifeAgent.initialize(tmp_path / "agent", clock=clock, provider=MockLLMProvider())
    assert agent.runtime.config.heartbeat_interval == timedelta(minutes=30)
    assert agent.runtime.timer_store.load()["heartbeat"].interval_seconds == 1800
