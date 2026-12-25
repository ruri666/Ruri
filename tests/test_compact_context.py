import json
from datetime import timedelta

from artificial_life.host import execution_prompt
from artificial_life.model_context import prepare_model_request
from artificial_life.storage import atomic_write_json
from test_lifecycle import fixture, MockHost


def test_activity_tree_is_ancestor_first_without_sibling_bodies(tmp_path):
    service, _, clock = fixture(tmp_path)
    agent = service.agent
    agent.create_activity(activity_id="root", name="研究声音", goal="理解节奏")
    agent.create_activity(activity_id="branch", name="比较节拍", parent_activity="root")
    agent.create_activity(activity_id="leaf", name="当前实验", parent_activity="branch")
    agent.create_activity(activity_id="other", name="别的分支", parent_activity="root")
    agent.activities.update_live_summary("root", "上层概览" * 1000, source_refs=["fixture:root"])
    agent.activities.update_live_summary("branch", "中层进展" * 1000, source_refs=["fixture:branch"])
    agent.activities.update_live_summary("other", "SIBLING_BODY" * 1000, source_refs=["fixture:other"])
    agent.start_activity("leaf", clock.now())
    before = agent.raw.agent.path.read_bytes()
    context = service.context_get("self")
    path = context["working"]["active_activity_path"]
    assert [v["activity_id"] for v in path] == ["root", "branch", "leaf"]
    assert [v["parent_activity"] for v in path] == [None, "root", "branch"]
    assert len(path[0]["summary"]) <= 120 and path[0]["truncated"]
    assert "SIBLING_BODY" not in json.dumps(context)
    assert all(v["source_ref"] in context["source_refs"] for v in path)
    assert agent.raw.agent.path.read_bytes() == before
    expanded = service.memory_search("activity:root", "activity")
    assert expanded["summary_nodes"][0]["summary"] == "上层概览" * 1000


def test_persona_once_and_state_history_does_not_grow_model_context(tmp_path):
    service, _, _ = fixture(tmp_path)
    persona = "这是用户指定的完整身份定义。" * 100
    atomic_write_json(tmp_path / "persona.json", {"id": "test", "definition": persona})
    service.agent.runtime.state.completed_goal_ids = ["completed-" + str(i) for i in range(10000)]
    context = service.context_get("self")
    encoded = json.dumps(context, ensure_ascii=False)
    assert encoded.count(persona) == 1
    assert "completed_goal_ids" not in encoded
    assert len(encoded) < 8000


def test_dialogue_recall_is_local_and_owner_scoped(tmp_path):
    from artificial_life.memory_review import memory_path
    class Host(MockHost):
        def run(self, request, cancel):
            self.calls.append(request)
            assert "tool_history" not in request
            matches = request["context"]["working"]["retrieved_memory"]["matches"]
            assert "secret-831" in str(matches)
            assert "WRONG-OTHER" not in str(request)
            return {"reply": "暗号是 secret-831。"}
    host = Host()
    service, life, clock = fixture(tmp_path, host)
    for owner, secret in (("one","secret-831"), ("other","WRONG-OTHER")):
        atomic_write_json(memory_path(tmp_path,owner), {"entries":{"together":{"旧暗号":{
            "text":secret,"refs":["manual:fixture"], "updated":clock.now().isoformat()}}}})
    schedule = (tmp_path / "plans/schedule.json").read_bytes()
    service.dialogue_begin("旧暗号是什么？", "one")
    life.dialogue.tick()
    assert len(host.calls) == 1
    assert (tmp_path / "plans/schedule.json").read_bytes() == schedule


def test_continuity_preserves_committed_pairs_across_two_compactions(tmp_path):
    from artificial_life.continuity import compact, inspect_context
    from threading import Event
    from unittest.mock import Mock
    service, _, clock = fixture(tmp_path)
    agent = service.agent
    inspect_context(tmp_path, 2048)
    host = Mock()
    for i in range(2):
        for j in range(10):
            t = service.dialogue_begin(f"记录{i}/{j}"+ "看海"*65, "default", execution_owner="host")
            service.dialogue_commit(t["turn_id"],"知道了")
        host.run.return_value = {"summary": f"摘要{i}"}
        compact(agent, host, Event())
        assert host.run.call_args.args[0]["previous"] == ("摘要0" if i else "")
    t = service.dialogue_begin("PRIVATE_OTHER","other",execution_owner="host")
    service.dialogue_commit(t["turn_id"], "私密回复")
    context = service.context_get("user","default")
    view = context["working"]["continuous_dialogue"]
    assert view["earlier"]["summary"] == "摘要1"
    assert view["exchanges"][-1]["user"].startswith("记录1/9")
    assert "PRIVATE_OTHER" not in str(context)
    assert inspect_context(tmp_path)["count"] == 2
    assert len([r for r in agent.raw.user.records() if r.conversation_id=="default"]) == 20


def test_model_request_projects_saved_plan_tree_and_is_idempotent():
    request = {"kind": "plan", "context": {"base": {
        "goals": [{"id": "g1", "parent_id": None, "status": "active", "title": "总目标", "metadata": {"body": "OLD_BODY" * 10000}},
                  {"id": "g2", "parent_id": "g1", "status": "active", "title": "子目标"}],
        "schedule": [{"id": "s1", "status": "planned", "metadata": {}},
                     {"id": "s2", "status": "planned", "metadata": {"parent_schedule_id": "s1", "declared_plan": {"body": "OLD_BODY" * 10000}}}]}},
        "recent_work": [{"path": "works/a.md", "text": "RECENT_WORK" * 1000}]}
    compact = prepare_model_request(request)
    assert [v["id"] for v in compact["context"]["base"]["goals"]] == ["g1", "g2"]
    assert [v["id"] for v in compact["context"]["base"]["schedule"]] == ["s1", "s2"]
    assert compact == prepare_model_request(compact)
    assert "OLD_BODY" not in execution_prompt(request)
    assert "OLD_BODY" in str(request)  # Projection never changes the saved plan.
    assert "RECENT_WORK" not in execution_prompt(compact)
    assert '"schema"' not in execution_prompt(compact, include_schema=False)


def test_raw_source_drilldown_is_exact_and_conversation_scoped(tmp_path):
    service, _, clock = fixture(tmp_path)
    one = service.agent.conversations.append_user("完整旧记录" * 1000, conversation_id="one", at=clock.now())
    other = service.agent.conversations.append_user("PRIVATE_OTHER", conversation_id="other", at=clock.now())
    ref = f"raw:user:{one.record_id}"
    result = service.memory_search(ref, conversation_id="one")
    assert result["raw_records"][0]["text"] == "完整旧记录" * 1000
    assert result["source_refs"] == [ref]
    assert not service.memory_search(f"raw:user:{other.record_id}", conversation_id="one")["raw_records"]
