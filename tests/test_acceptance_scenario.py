"""Fixed 90-minute logical scenario, run through both production adapters.

Offline transport fixtures are explicit; paid-model endurance is a separate script.
"""
import json
import hashlib
import runpy
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from artificial_life import PersistentLifeAgent, TestClock
from artificial_life.api_host import APIConfig, APIHost
from artificial_life.host import CodexHost
from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import HarnessProvider, PluginService
from test_api_host import api  # shared local HTTP fixture, never a paid model


def answer(request):
    result = dict(name="", goal="", body="", reply="", steps=[])
    if request["kind"] == "plan":
        result.update(name="自主写作", goal="完成小片段", steps=["写雨夜片段", "整理片段"])
        updates = request["context"]["base"].get("recent_dialogue_updates", [])
        goals = request["context"]["base"].get("goals", [])
        if any("安排" in u["user_text"] for u in updates) and not any(g["title"] == "晴雨灯小任务" for g in goals):
            result.update(name="晴雨灯小任务", goal="完成晴雨灯便签", steps=["写晴雨灯便签", "检查晴雨灯便签"])
    elif request["kind"] == "route":
        result["routing"] = {"action": "continue", "activity_id": "", "reason": "离线场景夹具继续原活动"}
    elif request["kind"] == "reply":
        if "安排" in request["message"]:
            result["reply"] = "收到晴雨灯需求，自主规划时会参考。"
        elif "名字" in request["message"]:
            records = request["context"]["working"]["recent_raw_user_agent_conversation"]
            assert any(r["role"] == "user" and "安排" in r["text"] and "晴雨灯" in r["text"] for r in records)
            result["reply"] = "便签叫晴雨灯。"
        else:
            result["reply"] = "暂停收到。"
    else:
        result["body"] = request["activity"]["name"] + "\n晴雨灯：出门前记得带伞。离线传输夹具成果。"
        if "晴雨灯" in request["activity"]["name"]:
            result["body"] = "晴雨灯\n\n出门前记得带伞。临出门前，看看玄关的小灯，再摸摸包里的折叠伞。天气可能在傍晚转凉，云也会慢慢聚起来。即使现在阳光很好，也别嫌它占地方。愿你走过每一条街，都有遮雨的余地，回到家时，衣角仍旧干爽。"
    return result


@pytest.fixture(params=["codex", "api"])
def adapter(request, tmp_path, api, monkeypatch):
    if request.param == "api":
        api.respond = lambda req: (200, answer(req))
        # Direct API execution must never resolve or launch any external agent.
        monkeypatch.setattr("subprocess.Popen", lambda *a, **k: pytest.fail("API launched subprocess"))
        return APIHost(tmp_path, APIConfig(base_url=api.url, key_env="LIFE_TEST_KEY", model="fixture"))

    class FixtureProcess:
        def __init__(self, command, stdin, **kwargs):
            assert command[1] == "exec" and "--ephemeral" in command
            assert command[command.index("--sandbox") + 1] == "read-only"
            req = json.loads(stdin.read().decode().rsplit("\n", 1)[-1])["input"]
            target = Path(command[command.index("-o") + 1])
            target.write_text(json.dumps(answer(req), ensure_ascii=False), encoding="utf-8")
            self.returncode = 0
        def poll(self):
            return self.returncode
    monkeypatch.setattr("subprocess.Popen", FixtureProcess)
    return CodexHost(tmp_path, executable="explicit-offline-codex-fixture")


def test_fixed_ninety_minute_contract(tmp_path, adapter):
    clock = TestClock(datetime(2026, 10, 24, tzinfo=timezone.utc))
    service = PluginService(PersistentLifeAgent.initialize(tmp_path, clock=clock, provider=HarnessProvider()))
    life = Lifecycle(service, adapter, interval=300)
    life.tick(); life.tick()  # autonomous first artifact, no user input
    assert not service.agent.raw.user.records()
    assert len(list((tmp_path / "works/autonomous").glob("*.md"))) == 1
    before_user = sorted(p.name for p in (tmp_path / "works/autonomous").glob("*.md"))
    original = next(a for a in service.agent.activities.all() if a.parent_activity)
    for minute in range(1, 91):
        clock.advance(timedelta(minutes=1))
        service.runner.run_once()
        if minute == 10:
            service.call("dialogue_begin", {"text": "安排一个简单任务：写晴雨灯带伞便签，再检查一次。", "conversation_id": "fixed"})
        if minute == 25:
            service.call("dialogue_begin", {"text": "便签的名字是什么？", "conversation_id": "fixed"})
        if minute == 35:
            service.call("lifecycle_control", {"action": "pause"})
            pause_before = sorted(p.name for p in (tmp_path / "works/autonomous").glob("*.md"))
            service.call("dialogue_begin", {"text": "暂停时回我一句晴雨灯。", "conversation_id": "fixed"})
        if minute == 36:
            pause_after = sorted(p.name for p in (tmp_path / "works/autonomous").glob("*.md"))
            service.call("lifecycle_control", {"action": "resume"})
        if minute == 45:
            before = {p: p.read_bytes() for folder in ("timeline", "memory") for p in (tmp_path / folder).rglob("*.jsonl")}
            due = life.state["next_wake_at"]
            service = PluginService(PersistentLifeAgent(tmp_path, clock=clock, provider=HarnessProvider()))
            life = Lifecycle(service, adapter, interval=300)
            assert life.state["next_wake_at"] == due
            assert all(p.read_bytes().startswith(b) for p, b in before.items())
            assert service.agent.activities.get(original.activity_id).status == "completed"
        count = len(list((tmp_path / "works/autonomous").glob("*.md")))
        for _ in range(3):
            life.dialogue.tick()
            life.tick()
        assert sum(a.status == "active" and not a.children for a in service.agent.activities.all()) <= 1
        if minute == 35:
            assert not life.state["enabled"]
            assert len(list((tmp_path / "works/autonomous").glob("*.md"))) == count
    history = service.dialogue_history("fixed")["records"]
    assert len([r for r in history if r["role"] == "agent"]) == 3
    assert [r["text"] for r in history if r["role"] == "agent"][1:] == ["便签叫晴雨灯。", "暂停收到。"]
    assert all(p.read_bytes().startswith(b) for p, b in before.items())
    blocks = service.agent.runtime.schedule.all()
    for mode in ("autonomous",):
        roots = [b.metadata["activity_root_id"] for b in blocks if b.metadata.get(mode) and "activity_root_id" in b.metadata]
        assert sum(service.agent.activities.get(a).status == "completed" for a in roots) >= 3
    assert not any(b.metadata.get("user_task") for b in blocks)
    snapshot = service.call("structure_get")
    assert len(snapshot["heartbeat"]["recent"]) >= 3
    assert snapshot["memory_tree"]["activity"] and snapshot["memory_tree"]["temporal"]
    facts = service.agent.runtime.timeline.events()
    artifacts = [e.payload for e in facts if e.event_type == "lifecycle.artifact_committed"]
    assert artifacts
    for fact in artifacts:
        assert hashlib.sha256(Path(fact["path"]).read_bytes()).hexdigest() == fact["sha256"]
    verifier = runpy.run_path(str(Path(__file__).parents[1] / "scripts/verify_endurance.py"))["evaluate_artifacts"]
    bundle = dict(decision_policy="independent-v1", state=service.call("state"), snapshot=snapshot, history=history,
                  health=service.call("health"), elapsed_seconds=5400,
                  actions=["task", "recall", "pause", "resume", "restart"],
                  receipts=dict(before_user_artifacts=before_user, pause_before=pause_before, pause_after=pause_after,
                                due_before=due, due_after=due,
                                restart_prefixes={str(p.relative_to(tmp_path)): dict(length=len(data), sha256=hashlib.sha256(data).hexdigest()) for p, data in before.items()}))
    result = verifier(tmp_path, bundle)
    assert result["status"] == "passed", result["failures"]
    assert result["user_acceptance"] == "pending"
