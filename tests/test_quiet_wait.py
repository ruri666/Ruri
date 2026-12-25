"""Fixed deterministic acceptance for quiet waiting; no prose or interest grading."""
from datetime import timedelta
import json

import pytest

from artificial_life.host import result_schema
from artificial_life.lifecycle import Lifecycle
from artificial_life.quiet_wait import decision, feedback, input_signature
from artificial_life.storage import read_json
from test_lifecycle import fixture, MockHost
from test_user_service import exchange


def wait_result(seconds=600):
    return {"planning_decision": {"action": "wait", "wait_seconds": seconds, "reason": "等待明确时间后重新考虑"}}


class WaitingHost(MockHost):
    def run(self, request, cancel):
        self.calls.append(request)
        return wait_result()


def test_paused_channel_stays_paused_when_context_changes(tmp_path):
    service, life, _ = fixture(tmp_path)
    service.call("lifecycle_control", {"action": "pause"})
    life.pulse.clear()
    exchange(service, "default", "新的近况不能代替恢复命令。")
    life.scheduler_pulse(); life.tick()
    assert not life.state["enabled"] and not life.pulse.is_set()
    assert not life.host.calls


@pytest.mark.parametrize("change", [
    lambda r: r["planning_decision"].update(wait_seconds=0),
    lambda r: r["planning_decision"].update(wait_seconds=299),
    lambda r: r["planning_decision"].update(wait_seconds=86401),
    lambda r: r["planning_decision"].update(wait_seconds=True),
    lambda r: r["planning_decision"].update(reason=""),
    lambda r: r.update(name="同时创建活动"),
    lambda r: r.update(steps=["不要假完成"]),
    lambda r: r["planning_decision"].update(action="unknown"),
])
def test_invalid_wait_cannot_create_wait_fact_or_work(tmp_path, change):
    result = wait_result(); change(result)
    class Invalid(WaitingHost):
        def run(self, request, cancel):
            return result
    service, life, _ = fixture(tmp_path, Invalid())
    with pytest.raises(ValueError):
        life.tick()
    assert not service.agent.activities.all()
    assert not any(e.event_type == "lifecycle.wait_committed" for e in service.agent.runtime.timeline.events())


def test_three_actual_empty_results_require_new_choice_without_global_wait(tmp_path):
    class Empty(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "work":
                self.calls.append(request)
                return {"body": "", "outcome": {"status": "completed", "kind": "rest"}}
            return super().run(request, cancel)
    service, life, clock = fixture(tmp_path, Empty())
    life.set_mode("continuous")
    for _ in range(5):
        life.tick()
    saved = read_json(tmp_path / "state/lifecycle.json", {})
    assert saved["needs_replan"] and not saved.get("quiet_wait")
    assert saved["phase"] == "planning_required"
    report = feedback(service.agent.runtime.timeline.events())
    assert report["consecutive_no_material_results"] == 3
    assert all(r["source_ref"].startswith("timeline:") for r in report["recent_results"])
    count = len(life.host.calls)
    life.scheduler_pulse(); life.tick()
    assert len(life.host.calls) == count+1
    assert life.host.calls[-1]["kind"] == "plan"


def test_one_nonempty_result_is_not_backed_off(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.tick(); life.tick()
    assert feedback(service.agent.runtime.timeline.events())["consecutive_no_material_results"] == 0
    assert not life.state.get("quiet_wait")


def test_empty_metadata_does_not_replace_real_deliverables_in_user_bridge(tmp_path):
    from test_user_service import completed
    service, life, _, _ = completed(tmp_path)
    before = service.work_list("owner")["results"]
    assert len(before) == 1
    for number in range(7):
        life.fact("lifecycle.artifact_committed", {"activity_id": f"empty-{number}", "body_present": False,
            "deliverables": [], "user_service": {"conversation_id": "owner"}})
    assert service.work_list("owner")["results"] == before
    assert service.context_get("user", "owner")["base"]["shared_user_work"] == before


def test_real_tool_receipt_is_material_even_without_prose(tmp_path):
    service, life, _ = fixture(tmp_path)
    for number in range(3):
        activity = f"tool-step-{number}"
        life.fact("lifecycle.plugin_completed", {"activity_id": f"call-{number}", "parent_activity_id": activity})
        life.fact("lifecycle.artifact_committed", {"activity_id": activity, "body_present": False, "deliverables": [], "input_signature": input_signature(service.agent)})
    life._backoff_empty_results(input_signature(service.agent))
    assert feedback(service.agent.runtime.timeline.events())["consecutive_no_material_results"] == 0
    assert not life.state.get("quiet_wait")


def test_planning_can_query_memory_before_deciding_without_intermediate_plan(tmp_path):
    class Searching(MockHost):
        def run(self, request, cancel):
            self.calls.append(request)
            if not request.get("tool_history"):
                return {"tool_calls": [{"capability": "memory.search", "arguments_json": json.dumps({"query": "用户的兴趣"})}]}
            return {"name":"自主了解兴趣", "goal":"选择具体探索方向", "steps":[]}
    service, life, _ = fixture(tmp_path, Searching())
    life.tick()
    assert len(life.host.calls) == 2 and len(service.agent.activities.all()) == 2
    paths = list((tmp_path / "runtime/adaptive").glob("*/00-tool.json"))
    assert len(paths) == 1 and read_json(paths[0], {})["status"] == "ok"
    assert "planning_decision" in result_schema(life.host.calls[0])["required"]


def test_pending_or_unrelated_conversation_does_not_change_signature(tmp_path):
    service, _, _ = fixture(tmp_path)
    before = input_signature(service.agent)
    exchange(service, "other", "其他会话。")
    assert input_signature(service.agent) == before
    service.call("dialogue_begin", {"text": "尚未完成的交流", "conversation_id": "default"})
    assert input_signature(service.agent) == before


def test_completed_empty_plans_do_not_dominate_next_service_plan(tmp_path):
    class SingleEmpty(MockHost):
        def run(self, request, cancel):
            self.calls.append(request)
            if request["kind"] == "plan":
                return {"name": "空动作夹具", "goal": "空动作夹具", "steps": ["一个空动作"]}
            return {"body": "", "outcome": {"status": "completed", "kind": "rest"}}
    service, life, _ = fixture(tmp_path, SingleEmpty())
    service.call("exploration_mode", {"mode": "user_service"})
    user_ref = exchange(service, "default", "我只是想玩玩，不是想做详细分析。")
    life.set_mode("continuous")
    life.tick(); life.tick(); life.tick()
    plan = life.host.calls[-1]
    assert plan["kind"] == "plan"
    assert not any(g["title"] == "空动作夹具" for g in plan["context"]["base"]["goals"])
    assert not any(v["name"] in {"空动作夹具", "一个空动作"} for v in plan["context"]["base"]["autonomous_activity_status"] if v["status"] == "completed")
    assert user_ref in plan["context"]["base"]["user_service"]["source_refs"]
    assert len([e for e in service.agent.runtime.timeline.events() if e.event_type == "lifecycle.artifact_committed"]) == 1


def test_nonempty_text_is_not_classified_by_idle_keywords(tmp_path):
    from artificial_life.quiet_wait import metadata_only_activities
    class Text(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "work":
                return {"body": "关于排版留白的实际说明文档。"}
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Text())
    life.tick(); life.tick()
    assert metadata_only_activities(service.agent.runtime.timeline.events(), service.agent.activities.all()) == set()
