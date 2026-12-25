import json
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from artificial_life.activity_plugins import ActivityPlugins
from artificial_life.host import Interrupted, result_schema, validate_result
from artificial_life.storage import atomic_write_json
from test_lifecycle import fixture, MockHost


PLUGIN = Path(__file__).resolve().parents[1] / "scripts/fixtures/video_research_plugin.py"


def configure(root):
    entries = [
        {"id": "videos.search", "description": "搜索本地视频资料", "read_only": True,
         "arguments": {"query": "string"}, "command": [sys.executable, "-X", "utf8", str(PLUGIN), "search"]},
        {"id": "research.notes", "description": "整理视频搜索结果", "read_only": True, "accepts_input": True,
         "arguments": {"topic": "string"}, "command": [sys.executable, "-X", "utf8", str(PLUGIN), "notes"]},
    ]
    atomic_write_json(root / "config/activity-plugins.json", {"version": 1, "plugins": entries})
    return entries


def actions():
    return [dict(step=1, capability="videos.search", arguments_json='{"query":"港口"}', input_from_step=0),
            dict(step=2, capability="research.notes", arguments_json='{"topic":"港口创作"}', input_from_step=1)]


class PluginHost(MockHost):
    def run(self, request, cancel):
        if request["kind"] == "plan":
            self.calls.append(request)
            return dict(name="港口资料研究", goal="搜索后整理写作参考", steps=["查找视频", "整理资料", "写参考短文"], plugin_actions=actions())
        return super().run(request, cancel)


def test_catalog_planning_cooperation_and_restart(tmp_path):
    configure(tmp_path)
    service, life, clock = fixture(tmp_path, PluginHost())
    life.tick()
    assert len(life.host.calls[0]["plugin_capabilities"]) == 2
    life.tick()
    assert len(life.host.calls) == 1  # plugin execution never calls a model
    clock.set(clock.now()+timedelta(seconds=31))
    life.tick()
    receipts = list((tmp_path / "works/plugin-activities").glob("*/调用回执.json"))
    data = [json.loads(p.read_text(encoding="utf-8")) for p in receipts]
    first = next(r for r in data if r["capability"] == "videos.search")
    second = next(r for r in data if r["capability"] == "research.notes")
    assert second["request"]["input"] == first["result"]
    # New lifecycle rebuilds context exclusively from persisted completed artifacts.
    from artificial_life.lifecycle import Lifecycle
    restarted = Lifecycle(service, life.host, interval=30)
    clock.set(clock.now()+timedelta(seconds=31))
    restarted.tick()
    assert len(life.host.calls) == 2
    assert len(life.host.calls[-1]["plugin_results"]) == 2
    assert {r["activity_id"] for r in restarted._plugin_results(None, include_recent=True)} == {first["activity_id"], second["activity_id"]}
    assert all(a.status == "completed" for a in service.agent.activities.all())
    before = receipts[0].read_bytes()
    life.plugins.execute(first["activity_id"], first["action"], None, threading.Event())
    assert receipts[0].read_bytes() == before


@pytest.mark.parametrize("mutate", [
    lambda a: a[0].update(capability="not.installed"),
    lambda a: a[0].update(arguments_json='{"query":12}'),
    lambda a: a[0].update(arguments_json='{"query":"港口","command":"evil"}'),
    lambda a: a[0].update(input_from_step=2),
    lambda a: a[1].update(step=1),
    lambda a: a[1].update(input_from_step=3),
])
def test_invalid_plan_creates_no_activities(tmp_path, mutate):
    configure(tmp_path)
    service, life, _ = fixture(tmp_path)
    plan = PluginHost().run({"kind": "plan"}, threading.Event())
    mutate(plan["plugin_actions"])
    with pytest.raises((ValueError, TypeError)):
        life._apply_plan(plan)
    assert service.agent.activities.all() == []


@pytest.mark.parametrize("mode", ["failure", "timeout", "cancel", "oversize", "invalid_json"])
def test_failed_calls_never_create_success_receipt(tmp_path, mode):
    entries = configure(tmp_path)
    code = {"failure": "raise SystemExit(3)", "timeout": "import time;time.sleep(3)",
            "cancel": "print('{}')", "oversize": "print('x'*40000)", "invalid_json": "print('broken')"}[mode]
    entries[0]["command"] = [sys.executable, "-c", code]
    entries[0]["timeout"] = 1
    atomic_write_json(tmp_path / "config/activity-plugins.json", {"version": 1, "plugins": entries})
    plugin = ActivityPlugins(tmp_path)
    cancel = threading.Event()
    if mode == "cancel":
        cancel.set()
    with pytest.raises((ValueError, TimeoutError, Interrupted)):
        plugin.execute("failure-test", actions()[0], None, cancel)
    assert not list(tmp_path.rglob("调用回执.json"))


def test_plugin_schema_opt_in_and_legacy_unchanged():
    base = dict(name="", goal="", body="", reply="", steps=[])
    assert validate_result(base) == base
    request = {"plugin_capabilities": [{"id": "test"}]}
    assert "plugin_actions" in result_schema(request)["required"]
    assert "plugin_actions" not in result_schema({})["required"]
    assert validate_result({**base, "plugin_actions": []}, request)


def test_final_verifier_and_chinese_report_without_models(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("plugin_audit", PLUGIN.parents[1] / "verify_plugin_activities.py")
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    class RecordedFixtureHost(PluginHost):
        def __init__(self, root):
            super().__init__()
            self.root = root
            self.calls = 0
        def run(self, request, cancel):
            self.calls += 1
            path = self.root / "runtime/executions" / str(self.calls)
            if request["kind"] == "plan":
                result = dict(name="港口资料研究", goal="搜索后整理写作参考", steps=["查找视频", "整理资料", "写参考短文"], plugin_actions=actions(), body="", reply="")
            else:
                result = dict(name="", goal="", steps=[], body="固定测试正文，不是实测。", reply="")
            atomic_write_json(path / "request.json", request)
            atomic_write_json(path / "result.json", result)
            return result
    monkeypatch.setattr(audit, "BudgetHost", RecordedFixtureHost)
    audit.produce(tmp_path)
    from datetime import datetime, timezone
    atomic_write_json(tmp_path / "最终收集.json", {"elapsed_seconds": 10, "error": None, "collection_count": 1,
                      "collected_at": datetime.now(timezone.utc).isoformat()})
    report = audit.verify(tmp_path)
    assert report["status"] == "passed", report
    assert report["user_acceptance"] == "pending"
    assert (tmp_path / "人类验收报告.md").stat().st_size
    assert (tmp_path / "工作产出").is_dir()
    # A modified final result must fail fixed verification.
    result = next((tmp_path / "codex/works/plugin-activities").glob("*/插件原始结果.json"))
    result.write_text('{}', encoding="utf-8")
    assert audit.verify(tmp_path)["checks"]["请求和结果指纹一致"] is False
