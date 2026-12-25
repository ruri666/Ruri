from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from artificial_life import (
    Goal,
    GoalLevel,
    LifeRuntime,
    LLMResult,
    MockLLMProvider,
    PersistentLifeAgent,
    PlanningProposal,
    ScheduleBlock,
    TestClock,
)


UTC = timezone.utc


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 18, hour, minute, tzinfo=UTC)


class ProposalProvider(MockLLMProvider):
    provider_name = "fixture"

    def __init__(self, proposal: dict[str, object]) -> None:
        super().__init__()
        self.proposal = proposal

    def plan(self, context: dict, candidates: list[dict]) -> LLMResult:
        self.calls.append({"method": "plan", "context": context, "candidates": candidates})
        return LLMResult(
            text=json.dumps(self.proposal, ensure_ascii=False),
            structured={"proposal": self.proposal},
            provider=self.provider_name,
            purpose="planning",
        )


class SummaryOutageProvider(ProposalProvider):
    def summarize(self, source_text: str, *, purpose: str, source_refs: list[dict], scale: str) -> LLMResult:
        raise RuntimeError("summary service unavailable")


def writer_schedule() -> list[Goal | ScheduleBlock]:
    return [
        Goal("large", GoalLevel.LARGE, "完成长篇"),
        Goal("medium", GoalLevel.MEDIUM, "完成章节", parent_id="large"),
        Goal("small", GoalLevel.SMALL, "完成场景", parent_id="medium"),
    ]


def test_planning_proposal_parses_and_reserved_free_is_valid() -> None:
    proposal = PlanningProposal.from_result(
        LLMResult(text='```json\n{"action":"reserved_free","reason":"暂时整理思路"}\n```')
    )
    assert proposal.action == "reserved_free"
    assert proposal.reason == "暂时整理思路"


def test_invalid_planning_proposal_cannot_mutate_activity(tmp_path: Path) -> None:
    provider = ProposalProvider({"action": "start_activity", "activity_id": "missing"})
    agent = PersistentLifeAgent.initialize(tmp_path / "agent", clock=TestClock(at(8)), provider=provider)
    agent.create_activity(activity_id="scene", name="写场景")

    result = agent.replan(at=at(8))

    assert result["accepted"] is False
    assert agent.activities.get("scene").status == "planned"
    assert not any(event.event_type == "activity.started" for event in agent.runtime.timeline.events())
    assert any(event.event_type == "planning.rejected" for event in agent.runtime.timeline.events())


def test_schedule_is_only_a_planning_candidate_until_provider_accepts_it(tmp_path: Path) -> None:
    provider = ProposalProvider({"action": "start_activity", "schedule_id": "writing"})
    goals = writer_schedule()
    schedule = [ScheduleBlock("writing", "small", at(9), at(12), activity_type="writing")]
    agent = PersistentLifeAgent.initialize(
        tmp_path / "agent",
        goals=goals,
        schedule=schedule,
        clock=TestClock(at(8)),
        provider=provider,
    )

    agent.heartbeat(at(8))
    assert not any(item.status == "active" for item in agent.activities.all())
    agent.heartbeat(at(9))

    activities = agent.activities.all()
    assert len(activities) == 1
    assert activities[0].status == "active"
    assert activities[0].metadata["schedule_id"] == "writing"
    assert agent.runtime.schedule.get("writing").start_at == at(9)
    assert agent.runtime.schedule.get("writing").end_at == at(12)
    assert len([call for call in provider.calls if call["method"] == "plan"]) == 1


def test_interrupted_activity_is_planned_for_resume_after_restart(tmp_path: Path) -> None:
    provider = ProposalProvider({"action": "resume_activity", "activity_id": "scene"})
    clock = TestClock(at(8))
    agent = PersistentLifeAgent.initialize(tmp_path / "agent", clock=clock, provider=provider)
    agent.create_activity(activity_id="scene", name="写场景")
    agent.start_activity("scene", at(8))
    agent.interrupt_activity("scene", "临时打断", at(9))

    restarted = PersistentLifeAgent(tmp_path / "agent", clock=clock, provider=provider)
    restarted.heartbeat(at(10))

    assert restarted.activities.get("scene").status == "active"
    assert any(event.event_type == "planning.accepted" for event in restarted.runtime.timeline.events())


def test_summary_provider_outage_does_not_undo_activity_fact(tmp_path: Path) -> None:
    provider = SummaryOutageProvider({"action": "reserved_free"})
    agent = PersistentLifeAgent.initialize(tmp_path / "agent", clock=TestClock(at(8)), provider=provider)
    agent.create_activity(activity_id="scene", name="写场景")
    agent.start_activity("scene", at(8))
    agent.complete_activity("scene", at(9))

    assert agent.activities.get("scene").status == "completed"
    assert agent.activities.get("scene").final_summary.startswith("事件摘要：")
    assert any(event.event_type == "activity.completed" for event in agent.runtime.timeline.events())


def test_legacy_runtime_activity_is_migrated_without_duplicate_facts(tmp_path: Path) -> None:
    root = tmp_path / "agent"
    goals = writer_schedule()
    schedule = [ScheduleBlock("writing", "small", at(9), at(12), activity_type="writing")]
    runtime = LifeRuntime.initialize(root, goals=goals, schedule=schedule, clock=TestClock(at(8)))
    runtime.heartbeat(at(9))
    fact_count = len([event for event in runtime.timeline.events() if event.event_type == "activity.started"])
    legacy_id = runtime.state.active_activity_id

    agent = PersistentLifeAgent(root, clock=TestClock(at(9)), provider=MockLLMProvider())

    assert legacy_id is not None
    migrated = agent.activities.get(legacy_id)
    assert migrated.status == "active"
    assert migrated.metadata["created_from"] == "legacy_runtime_projection"
    assert len([event for event in agent.runtime.timeline.events() if event.event_type == "activity.started"]) == fact_count
    assert not any(candidate.get("schedule_id") == "writing" for candidate in agent.planning.candidates(at(9)))
