"""Deterministic persisted-artifact checks; no semantic grading or real model calls."""
import hashlib
import json
import re
import shutil
import subprocess
import threading
from datetime import timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from artificial_life.deliverables import persist, validate
from artificial_life.exploration import assess_intent
from artificial_life.host import execution_prompt, exploration_guidance, result_schema
from artificial_life.lifecycle import Lifecycle
from artificial_life.storage import atomic_write_json, read_json
from artificial_life.webui import create_server, WebUIConfig
from test_lifecycle import fixture, MockHost


def exchange(service, cid, text):
    turn = service.call("dialogue_begin", {"text": text, "conversation_id": cid})
    service.call("dialogue_commit", {"turn_id": turn["turn_id"], "reply": "已提交的历史交流夹具。"})
    return "raw:user:" + turn["user"]["record_id"]


class ServiceHost(MockHost):
    """Fixture produces a real file; it cannot prove genuine utility or language quality."""
    def __init__(self, root):
        super().__init__()
        self.root = root

    def run(self, request, cancel):
        atomic_write_json(self.root / f"runtime/fixture-host/{len(self.calls):02}.json", request)
        self.calls.append(request)
        if request["kind"] == "plan":
            refs = request["context"]["base"]["user_service"]["source_refs"]
            return {"name": "制作录音文件名整理器", "goal": "提供离线文件名整理小工具", "steps": ["制作可保存的小工具"],
                    "service_intent": {"need": "历史交流提到整理录音文件名", "expected_help": "减少手动整理文件名的步骤", "source_refs": refs}}
        if request["kind"] == "reply":
            return {"reply": "夹具回复：保存了录音文件名整理器，真实收益尚未验证。"}
        return {"body": "明确标注的离线夹具：生成了文件名整理器。使用方法：保存HTML，在本地打开，输入文件名。没有自动重命名用户文件。",
                "deliverables": [{"name": "recording-names.html", "content": '<!doctype html><html lang="zh"><meta charset="utf-8"><title>录音文件名整理器</title><label>输入文件名<textarea id="names"></textarea></label><button id="go">整理</button><pre id="out"></pre><script>document.getElementById("go").onclick=()=>{document.getElementById("out").textContent=document.getElementById("names").value.split("\\n").map(s=>s.trim().replace(/\\s+/g,"_")).filter(Boolean).join("\\n")}</script></html>'}]}


def completed(root):
    service, life, clock = fixture(root, ServiceHost(root))
    ref = exchange(service, "owner", "我最近在整理录音，文件名里到处是多余空格，每个手动改挺费劲。")
    service.call("exploration_mode", {"mode": "user_service", "conversation_id": "owner"})
    assert not service.state()["pending_turns"]
    life.tick(); life.tick()
    return service, life, clock, ref


def test_default_switch_and_restart_preserve_control_and_persona(tmp_path):
    service, life, _ = fixture(tmp_path)
    assert service.call("exploration_get") == {"mode": "persona", "conversation_id": "default"}
    service.call("lifecycle_control", {"action": "pause"})
    before = {"schedule": service.state()["schedule"], "due": life.state["next_wake_at"],
              "persona": service.agent.runtime.config.persona, "mode": life.state["mode"]}
    life.cancel.clear()
    service.call("exploration_mode", {"mode": "user_service", "conversation_id": "owner"})
    after = {"schedule": service.state()["schedule"], "due": life.state["next_wake_at"],
             "persona": service.agent.runtime.config.persona, "mode": life.state["mode"]}
    assert after == before and not life.state["enabled"] and not life.cancel.is_set()
    assert not life.dialogue.cancel.is_set()
    restarted = Lifecycle(service, MockHost(), mode="rhythm")
    assert restarted.status()["exploration"] == {"mode": "user_service", "conversation_id": "owner"}
    assert not restarted.state["enabled"]
    assert read_json(tmp_path / "config/exploration.json", {})["mode"] == "user_service"


@pytest.mark.parametrize("args", [{"mode": "bad"}, {"mode": "user_service", "conversation_id": "../escape"}])
def test_invalid_settings_leave_no_config(tmp_path, args):
    service, _, _ = fixture(tmp_path)
    with pytest.raises(ValueError):
        service.call("exploration_mode", args)
    assert not (tmp_path / "config/exploration.json").exists()


def test_service_context_uses_only_completed_owner_exchanges(tmp_path):
    service, _, _ = fixture(tmp_path)
    owner = exchange(service, "owner", "我在整理录音命名。")
    stranger = exchange(service, "other", "另一个会话的独有内容：红色狐狸。")
    service.call("dialogue_begin", {"text": "尚未完成的交流：紫色木箱", "conversation_id": "owner"})
    service.call("exploration_mode", {"mode": "user_service", "conversation_id": "owner"})
    context = service.context_get("self")
    packet = context["base"]["user_service"]
    assert owner in packet["source_refs"] and stranger not in packet["source_refs"]
    assert "红色狐狸" not in json.dumps(packet, ensure_ascii=False)
    assert "紫色木箱" not in json.dumps(packet, ensure_ascii=False)
    assert all(x["conversation_id"] == "owner" for x in context["base"]["recent_dialogue_updates"])
    assert "当前为用户服务探索模式" in exploration_guidance({"context": context})
    assert "user_service" not in service.context_get("user", "other")["base"]


def test_no_new_command_can_produce_hashed_work_and_chat_context(tmp_path):
    service, life, _, ref = completed(tmp_path)
    requests = sorted((tmp_path / "runtime/fixture-host").glob("*.json"))
    plan = read_json(requests[0], {})
    assert plan["kind"] == "plan" and "message" not in plan and "user_request" not in plan
    assert ref in plan["context"]["base"]["user_service"]["source_refs"]
    events = service.agent.runtime.timeline.events()
    artifact = next(e.payload for e in events if e.event_type == "lifecycle.artifact_committed")
    assert artifact["user_service"]["verified_source_refs"]
    assert not artifact["user_service"]["benefit_verified"]
    file = artifact["deliverables"][0]
    path = tmp_path / file["path"]
    assert path.is_file() and path.stat().st_size > 0
    assert hashlib.sha256(path.read_bytes()).hexdigest() == file["sha256"]
    assert file["execution_verified"] is False
    assert "录音文件名整理器" in path.read_text(encoding="utf-8")
    context = service.context_get("user", "owner")
    assert context["base"]["shared_user_work"][0]["deliverables"] == [file]
    assert context["base"]["shared_user_work"][0]["source_ref"] in context["source_refs"]
    assert not service.context_get("user", "other")["base"]["shared_user_work"]
    assert not service.context_get("user", "other")["base"]["autonomous_activity_status"]
    service.call("dialogue_begin", {"text": "刚才忙什么了？", "conversation_id": "owner"})
    life.dialogue.tick()
    assert service.dialogue_history("owner")["records"][-1]["text"].startswith("夹具回复")
    assert not life.cancel.is_set()


def test_source_assessment_never_upgrades_unknown_or_other_conversation(tmp_path):
    service, _, _ = fixture(tmp_path)
    owner = exchange(service, "owner", "我在整理录音。")
    other = exchange(service, "other", "别的会话。")
    assessment = assess_intent(service.agent.raw, "owner", {"source_refs": [owner, other, "raw:user:missing"], "need": "推测"})
    assert assessment["verified_source_refs"] == [owner]
    assert assessment["unverified_source_refs"] == [other, "raw:user:missing"]
    assert assessment["benefit_verified"] is False


def test_return_to_persona_and_workspaces_are_isolated(tmp_path):
    service, _, _ = fixture(tmp_path / "a")
    other, _, _ = fixture(tmp_path / "b")
    service.call("exploration_mode", {"mode": "user_service"})
    assert other.exploration_get()["mode"] == "persona"
    service.call("exploration_mode", {"mode": "persona"})
    context = service.context_get("self")
    assert "user_service" not in context["base"]
    assert exploration_guidance({"context": context}) == ""


@pytest.mark.parametrize("name", ["../escape.py", "/abs.py", "C:\\file.py", "sub/file.py", "CON.py", "file.exe"])
def test_deliverable_paths_cannot_escape(tmp_path, name):
    with pytest.raises(ValueError):
        persist(tmp_path, "activity", [{"name": name, "content": "text"}])
    assert not (tmp_path / "works").exists()


def test_duplicate_files_and_size_limits_fail_before_writes(tmp_path):
    with pytest.raises(ValueError):
        persist(tmp_path, "activity", [{"name": "X.py", "content": "a"}, {"name": "x.py", "content": "b"}])
    with pytest.raises(ValueError):
        persist(tmp_path, "activity", [{"name": "big.txt", "content": "a"*256001}])
    assert not (tmp_path / "works").exists()


def test_retry_does_not_overwrite_bundle(tmp_path):
    first = persist(tmp_path, "same-activity", [{"name": "tool.py", "content": "print(1)"}])[0]
    second = persist(tmp_path, "same-activity", [{"name": "tool.py", "content": "print(2)"}])[0]
    assert first["path"] != second["path"]
    assert (tmp_path / first["path"]).read_text() == "print(1)"


def test_fixture_tool_transforms_actual_input(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the deterministic fixture JavaScript behavior check")
    service, _, _, _ = completed(tmp_path)
    file = service.work_list("owner")["results"][0]["deliverables"][0]
    html = (tmp_path / file["path"]).read_text(encoding="utf-8")
    code = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    program = ('const vm=require("node:vm");const fs=require("node:fs");'
        'const nodes={names:{value:" intro  A.wav \\n take  B.wav "},go:{},out:{}};'
        'vm.runInNewContext(fs.readFileSync(0,"utf8"),{document:{getElementById:id=>nodes[id]}},{timeout:1000});'
        'nodes.go.onclick();process.stdout.write(JSON.stringify(nodes.out.textContent));')
    response = subprocess.run([node, "-e", program], input=code, text=True, encoding="utf-8", capture_output=True, timeout=5, check=True)
    assert json.loads(response.stdout) == "intro_A.wav\ntake_B.wav"


def test_file_api_checks_hash_and_conversation(tmp_path):
    service, _, _, _ = completed(tmp_path)
    file = service.work_list("owner")["results"][0]["deliverables"][0]
    assert service.work_file(file["path"], "owner")["sha256"] == file["sha256"]
    with pytest.raises(ValueError):
        service.work_file(file["path"], "other")
    with pytest.raises(ValueError):
        service.work_file("persona.json", "owner")
    (tmp_path / file["path"]).write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="integrity"):
        service.work_file(file["path"], "owner")


def test_web_download_is_attachment_and_selector_is_present(tmp_path):
    service, _, _, _ = completed(tmp_path)
    server = create_server(service, WebUIConfig(port=0, conversation_id="owner"))
    worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base) as response:
            html = response.read().decode()
        assert 'id="exploration-mode"' in html and 'id="user-work"' in html
        with urlopen(base + "/api/work?conversation_id=owner") as response:
            result = json.load(response)["results"][0]
        from urllib.parse import urlencode
        url = base + "/api/work-file?" + urlencode({"conversation_id": "owner", "path": result["deliverables"][0]["path"]})
        with urlopen(url) as response:
            assert response.headers["Content-Type"] == "application/octet-stream"
            assert response.headers["Content-Disposition"].startswith("attachment;")
            assert hashlib.sha256(response.read()).hexdigest() == result["deliverables"][0]["sha256"]
        with pytest.raises(HTTPError) as error:
            urlopen(base + "/api/work-file?path=../config/exploration.json")
        assert error.value.code == 404
    finally:
        server.shutdown(); server.server_close(); worker.join(3)


def test_schemas_cover_service_intent_discoveries_and_files():
    context = {"base": {"exploration": {"mode": "user_service"}}}
    assert "service_intent" in result_schema({"kind": "plan", "context": context})["required"]
    schema = result_schema({"kind": "work", "allow_discovery": True, "context": context})
    assert "deliverables" in schema["required"]
    assert "service_intent" in schema["properties"]["discoveries"]["items"]["required"]
    assert "service_intent" not in result_schema({"kind": "plan"})["required"]


def test_fixed_verifier_is_read_only_and_catches_modified_deliverable(tmp_path, monkeypatch):
    service, life, _, _ = completed(tmp_path)
    service.call("dialogue_begin", {"text": "刚才做什么了？", "conversation_id": "owner"})
    life.dialogue.tick()
    atomic_write_json(tmp_path / "fixture.json", {"real_model": False, "user_acceptance": "pending"})
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    from verify_user_service import evaluate
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()}
    result = evaluate(tmp_path)
    assert result["passed"] is True
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()}
    path = tmp_path / result["files"][0]["path"]
    path.write_text("modified", encoding="utf-8")
    assert evaluate(tmp_path)["passed"] is False
