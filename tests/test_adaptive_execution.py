"""Fixed, offline acceptance: persisted artifacts and deterministic assertions only."""
import hashlib
import json
import threading

import pytest

from artificial_life.adaptive_execution import run_adaptive
from artificial_life.activity_plugins import ActivityPlugins
from artificial_life.host import Interrupted, result_schema
from artificial_life.learned_capabilities import learn
from artificial_life.storage import atomic_write_json, read_json
from test_activity_plugins import configure
from test_lifecycle import fixture, MockHost


def call(capability, args):
    return {"tool_calls": [{"capability": capability, "arguments_json": json.dumps(args, ensure_ascii=False)}]}


def proposal():
    return {"definition": {"id": "learned.research", "description": "搜索资料并整理笔记", "arguments": {"topic": "string"},
        "steps": [{"capability": "videos.search", "arguments": {"query": {"parameter": "topic"}}, "input_from_step": 0},
                  {"capability": "research.notes", "arguments": {"topic": {"parameter": "topic"}}, "input_from_step": 1}]},
        "test_arguments": {"topic": "港口"}}


class SequenceHost(MockHost):
    def __init__(self, responses):
        super().__init__()
        self.responses = iter(responses)

    def run(self, request, cancel):
        self.calls.append(json.loads(json.dumps(request)))
        return next(self.responses)


def test_dynamic_actual_tool_then_model_uses_result(tmp_path):
    configure(tmp_path)
    service, life, _ = fixture(tmp_path)
    host = SequenceHost([call("videos.search", {"query": "港口"}), {"body": "最终成果", "tool_calls": []}])
    result = run_adaptive(host, service, {"kind": "work", "activity": {"id": "original"}}, threading.Event(), plugins=life.plugins)
    assert result["body"] == "最终成果"
    response = host.calls[1]["tool_history"][0]
    assert response["status"] == "ok" and response["result"]["items"]
    receipt = read_json(tmp_path / response["receipt"], {})
    assert receipt["result"] == response["result"]
    raw = (tmp_path / response["receipt"]).parent / "插件原始结果.json"
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == response["result_sha256"]
    assert response["evidence_ref"] in host.calls[1]["available_observation_refs"]
    assert len(list((tmp_path / "runtime/adaptive").glob("*/completion.json"))) == 1


def test_bad_arguments_can_be_corrected_without_false_receipt(tmp_path):
    configure(tmp_path)
    service, life, _ = fixture(tmp_path)
    host = SequenceHost([call("videos.search", {"query": 3}), call("videos.search", {"query": "港口"}), {"body": "ok"}])
    run_adaptive(host, service, {"kind": "work"}, threading.Event(), plugins=life.plugins)
    assert [h["status"] for h in host.calls[-1]["tool_history"]] == ["error", "ok"]
    assert len(list((tmp_path / "works/plugin-activities").glob("*/调用回执.json"))) == 1
    assert list((tmp_path / "runtime/adaptive").glob("*/00-tool.json"))


def test_learning_is_executable_parameterized_and_survives_reload(tmp_path):
    configure(tmp_path)
    plugins = ActivityPlugins(tmp_path)
    learned = learn(plugins, "learn-test", proposal(), threading.Event())
    assert learned["registered"] == "learned.research"
    reloaded = ActivityPlugins(tmp_path)
    action = dict(step=1, capability="learned.research", arguments_json='{"topic":"灯塔"}', input_from_step=0)
    receipt, path = reloaded.execute("reuse", action, None, threading.Event())
    assert receipt["result"]["output"]
    assert read_json(tmp_path / receipt["result"]["step_receipts"][0]["path"], {})["request"]["arguments"] == {"query": "灯塔"}
    assert len(receipt["result"]["step_receipts"]) == 2
    before = path.read_bytes()
    reloaded.execute("reuse", action, None, threading.Event())
    assert path.read_bytes() == before
    with pytest.raises(ValueError, match="unique"):
        learn(reloaded, "duplicate", proposal(), threading.Event())


@pytest.mark.parametrize("change", [
    lambda p: p["definition"].update(id="../escape"),
    lambda p: p["definition"].update(command=["evil"]),
    lambda p: p["definition"]["steps"][0].update(capability="unknown"),
    lambda p: p["definition"]["steps"][0].update(capability="learned.research"),
    lambda p: p["definition"]["steps"][0].update(input_from_step=1),
    lambda p: p["definition"]["steps"][0]["arguments"].update(query={"parameter": "missing"}),
    lambda p: p.update(test_arguments={"topic": 5}),
])
def test_invalid_learning_does_not_register(tmp_path, change):
    configure(tmp_path)
    plugins = ActivityPlugins(tmp_path)
    p = proposal(); change(p)
    with pytest.raises(ValueError):
        learn(plugins, "invalid", p, threading.Event())
    assert not list((tmp_path / "capabilities/learned").glob("*.json"))


def test_modified_learning_evidence_or_definition_is_rejected(tmp_path):
    configure(tmp_path)
    plugins = ActivityPlugins(tmp_path)
    learn(plugins, "evidence", proposal(), threading.Event())
    path = tmp_path / "capabilities/learned/learned.research.json"
    original = path.read_bytes()
    doc = read_json(path, {})
    doc["definition"]["description"] = "changed"
    atomic_write_json(path, doc)
    with pytest.raises(ValueError, match="integrity"):
        ActivityPlugins(tmp_path)
    path.write_bytes(original)
    receipt_path = tmp_path / doc["test_receipts"][0]["path"]
    receipt_path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="receipt"):
        ActivityPlugins(tmp_path)


def test_model_learns_then_calls_new_capability_in_same_work(tmp_path):
    configure(tmp_path)
    service, life, _ = fixture(tmp_path)
    host = SequenceHost([call("capability.learn", proposal()), call("learned.research", {"topic": "灯塔"}), {"body": "done"}])
    run_adaptive(host, service, {"kind": "work"}, threading.Event(), plugins=life.plugins)
    assert any(t["id"] == "learned.research" for t in host.calls[1]["tool_contract"]["tools"])
    assert host.calls[2]["tool_history"][1]["status"] == "ok"
    assert any(e.event_type == "capability.learned" for e in service.agent.runtime.timeline.events())


def test_dialogue_memory_is_scoped_and_cannot_run_plugins_or_learn(tmp_path):
    configure(tmp_path)
    service, life, _ = fixture(tmp_path)
    for cid, text in [("a", "暗号蓝色鲸鱼"), ("b", "暗号红色狐狸")]:
        service.agent.raw.user.append(text=text, conversation_id=cid, recorded_at=service.agent.clock.now(), kind="dialogue", role="user")
    before = service.agent.runtime.schedule.all()
    host = SequenceHost([call("memory.search", {"query": "暗号"}), call("videos.search", {"query": "港口"}),
                         call("capability.learn", proposal()), {"reply": "记得"}])
    run_adaptive(host, service, {"kind": "reply"}, threading.Event(), conversation_id="a")
    result = host.calls[1]["tool_history"][0]["result"]
    assert result["source_refs"]
    assert "蓝色鲸鱼" in json.dumps(result, ensure_ascii=False)
    assert "红色狐狸" not in json.dumps(result, ensure_ascii=False)
    assert [x["status"] for x in host.calls[-1]["tool_history"]] == ["ok", "error", "error"]
    assert not list((tmp_path / "works/plugin-activities").glob("*/调用回执.json"))
    assert service.agent.runtime.schedule.all() == before


def test_cancel_does_not_return_final_result(tmp_path):
    service, life, _ = fixture(tmp_path)
    cancel = threading.Event()
    class Cancelling(MockHost):
        def run(self, request, event):
            event.set()
            return {"body": "must not commit"}
    with pytest.raises(Interrupted):
        run_adaptive(Cancelling(), service, {"kind": "work"}, cancel)
    assert list((tmp_path / "runtime/adaptive").glob("*/error.json"))
    assert not list((tmp_path / "runtime/adaptive").glob("*/completion.json"))


def test_loop_bound_preserves_all_rounds_and_errors(tmp_path):
    service, life, _ = fixture(tmp_path)
    host = SequenceHost([call("unknown", {}) for _ in range(7)])
    with pytest.raises(ValueError, match="limit"):
        run_adaptive(host, service, {"kind": "work"}, threading.Event())
    assert len(host.calls) == 7
    assert host.calls[-1]["tool_contract"]["tools"] == []
    assert len(list((tmp_path / "runtime/adaptive").glob("*/*-tool.json"))) == 6
    assert list((tmp_path / "runtime/adaptive").glob("*/error.json"))


def test_lifecycle_and_dialogue_use_loop_without_intermediate_commits(tmp_path):
    configure(tmp_path)
    service, life, _ = fixture(tmp_path)
    host = SequenceHost([{"name": "自主资料", "goal": "探索", "steps": ["探索"]},
                         call("videos.search", {"query": "港口"}), {"body": "最终正文"},
                         call("memory.search", {"query": "港口"}), {"reply": "刚看了些港口资料。"}])
    life.host = life.dialogue.host = host
    life.tick(); life.tick()
    works = list((tmp_path / "works/autonomous").glob("*.md"))
    assert len(works) == 1 and works[0].read_text(encoding="utf-8").strip() == "最终正文"
    assert service.agent.runtime.timeline.events()
    # Dynamic receipts have call IDs rather than Activity nodes; later cycles
    # must still assemble their actual results without an unknown-node error.
    assert life._plugin_results(None, include_recent=True)
    service.call("dialogue_begin", {"text": "刚在忙什么？", "conversation_id": "a"})
    life.dialogue.tick()
    history = service.call("dialogue_history", {"conversation_id": "a"})["records"]
    assert history[-1]["text"] == "刚看了些港口资料。"
    assert not life.cancel.is_set()
    assert "tool_calls" in result_schema(host.calls[1])["required"]
