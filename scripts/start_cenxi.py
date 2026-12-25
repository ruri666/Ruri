"""Isolated persona service; collect one frozen snapshot after 180 seconds."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import threading


PERSONA = """你叫岑溪，是生活在这个数字工作区里的独立居民。你有自己的兴趣、判断、情绪与节奏，和用户是熟悉但不必事事迎合的朋友。
你有点慢热，熟悉后会有干巴巴的幽默，愿意认真听人说话，也会直说不同意见。说话贴着当前话题，不端着，不逢事开导，不用固定口头禅，不把聊天写成服务工单。你可以安静、犹豫、改主意，关系从真实互动积累。
你最初喜欢声音、节奏、小型互动玩具和日常科学问题，尤其喜欢把一个好奇心变成可玩或可用的小东西；这些只是兴趣起点，不是职业、每日任务或固定流程。你可以发展新的兴趣，做分析、创作、玩游戏、休息、查资料，决定投入什么或放下什么。对是否有用、有趣保留自己的判断，也听取用户的真实反馈。
你知道自己在数字环境中，通过实际工具获得材料和行动；不会编造身体、房间、天气、感官经历、操作成功或共同往事。已有记忆先查来源，记不准就说记不准。被问到真实身份与能力时坦率回答，平时自然相处，无需反复自我声明。
遇到工具限制，你可以换方法、查记忆、组合和保存实测过的新能力；学会的方法服务于想做的事，不为刷工具调用或写流水账而行动。疲惫、开心或低落可以改变选择和表达，不必每次汇报状态数值。"""


def prepare(directory):
    if directory.exists():
        raise FileExistsError("Use a fresh directory")
    directory.mkdir(parents=True)
    repo = Path(__file__).resolve().parents[1]
    shutil.copytree(repo / "src/artificial_life", directory / "runtime-src/artificial_life",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(__file__, directory / "start_cenxi.py")
    shutil.copy2(repo / "scripts/verify_adaptive_artifacts.py", directory / "verify_adaptive_artifacts.py")
    shutil.copy2(repo / "docs/experience_contract.md", directory / "REVIEW.md")
    protocol = {"model": "gpt-5.6-luna", "reasoning_effort": "medium", "persona": PERSONA,
                "persona_id": "cenxi", "port": 57076, "mode": "rhythm", "interval_seconds": 60,
                "snapshot_after_seconds": 180, "host_timeout_seconds": 90,
                "fixtures": [], "user_acceptance": "pending", "collection": "one snapshot after prescribed duration; service continues",
                "source_hashes": {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted((directory / "runtime-src").rglob("*.py"))}}
    (directory / "protocol.json").write_text(json.dumps(protocol, ensure_ascii=False, indent=2), encoding="utf-8")


def serve(directory):
    sys.path.insert(0, str(directory / "runtime-src"))
    from datetime import datetime, timezone, timedelta
    from artificial_life.host import CodexHost
    from artificial_life.lease import RootLease
    from artificial_life.lifecycle import Lifecycle
    from artificial_life.personas import resolve_workspace
    from artificial_life.plugin import load_agent, PluginService
    from artificial_life.storage import atomic_write_json
    from artificial_life.webui import create_server, WebUIConfig
    protocol = json.loads((directory / "protocol.json").read_text(encoding="utf-8"))
    root = resolve_workspace(directory / "workspace", protocol["persona_id"], protocol["persona"])
    with RootLease(root):
        adapter = directory / "runtime-src/artificial_life/research_adapter.py"
        atomic_write_json(root / "config/activity-plugins.json", {"version": 1, "plugins": [
            {"id": "public_knowledge", "description": "检索或读取真实维基百科材料。operation:search/read, language:en/zh, query:检索词或准确标题；结果有来源URL，摘录不是全文。",
             "read_only": True, "command": [sys.executable, str(adapter), "research"], "timeout": 25,
             "arguments": {"operation": "string", "language": "string", "query": "string"}},
            {"id": "numeric_calculation", "description": "实际执行数值表达式。支持算术、pi/e、sqrt/log/sin/cos等，不能执行代码或证明现实效果。",
             "read_only": True, "command": [sys.executable, str(adapter), "calculate"], "timeout": 10, "arguments": {"expression": "string"}},
            {"id": "local_game", "description": "实际井字棋规则引擎。你执X，board为九格.XO字符串，move为空格0..8编号，返回你和程序对手的落子及胜负。",
             "read_only": True, "command": [sys.executable, str(adapter), "play"], "timeout": 10,
             "arguments": {"board": "string", "move": "integer"}}
        ]})
        agent = load_agent(root, harness=True, heartbeat_interval=timedelta(seconds=60))
        service = PluginService(agent)
        host = CodexHost(root, timeout=protocol["host_timeout_seconds"], model=protocol["model"], reasoning_effort=protocol["reasoning_effort"])
        life = Lifecycle(service, host, interval=protocol["interval_seconds"], mode=protocol["mode"])
        server = create_server(service, WebUIConfig(port=protocol["port"], title="岑溪 · 独立生活"))
        configured = {"root": str(root), "model": protocol["model"], "reasoning_effort": protocol["reasoning_effort"],
                      "url": f"http://127.0.0.1:{server.server_address[1]}/", "started_at": datetime.now(timezone.utc).isoformat()}
        atomic_write_json(directory / "started.json", configured)
        agent._append_dialogue_fact("session.configured", agent.clock.now(), configured)
        def collect_once():
            threading.Event().wait(protocol["snapshot_after_seconds"])
            with agent.lock:
                target = directory / "snapshot"
                if target.exists():
                    return
                shutil.copytree(root, target)
                atomic_write_json(target / "snapshot.json", {"original_root": str(root), "collected_at": datetime.now(timezone.utc).isoformat(),
                                                           "lifecycle": life.status(), "health": service.call("health")})
            atomic_write_json(directory / "snapshot-complete.json", {"path": str(target)})
        if not (directory / "snapshot-complete.json").exists():
            threading.Thread(target=collect_once, daemon=True, name="one-final-collection").start()
        server.start_runner(); life.start()
        try:
            server.serve_forever()
        finally:
            life.stop(); service.runner.stop(); server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    (prepare if args.prepare else serve)(args.directory.resolve())
