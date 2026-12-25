"""Unprompted real-clock trial; no ongoing agent observation or semantic grader."""
from __future__ import annotations
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "runtime-src" if (HERE / "runtime-src").exists() else HERE.parent / "src"))
from artificial_life.host import CodexHost
from artificial_life.lease import RootLease
from artificial_life.lifecycle import Lifecycle
from artificial_life.personas import resolve_workspace
from artificial_life.plugin import PluginService, load_agent
from artificial_life.storage import atomic_write_json, atomic_write_text, read_json
from artificial_life.webui import create_server, WebUIConfig

LOCAL = timezone(timedelta(hours=8))


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(directory):
    return {p.relative_to(directory).as_posix(): digest(p) for p in sorted(directory.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


def prepare(directory, seconds):
    if directory.exists():
        raise FileExistsError("Use a new directory; preserve all previous evidence")
    directory.mkdir(parents=True)
    shutil.copytree(HERE.parent / "src/artificial_life", directory / "runtime-src/artificial_life",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(__file__, directory / "run_curiosity_trial.py")
    atomic_write_json(directory / "source-hashes.json", manifest(directory / "runtime-src"))
    atomic_write_json(directory / "protocol.json", {
        "version": 1, "duration_seconds": seconds, "model": "gpt-5.6-luna", "reasoning_effort": "medium",
        "persona": "好奇宝宝", "mode": "continuous", "initial_user_instructions": [],
        "seeded_goals": [], "seeded_activities": [], "scheduled_inputs": [],
        "maintenance_heartbeat_seconds": 60, "work_cooldown_seconds": 0,
        "optional_capabilities": ["public_knowledge", "numeric_calculation", "local_game"],
        "collection_policy": "once after duration, no live progress polling or semantic grading",
        "runner_sha256": digest(directory / "run_curiosity_trial.py"), "user_acceptance": "pending"})
    atomic_write_text(directory / "REVIEW.md", "# 产物采集说明\n\n本程序仅运行和保存最终产物，不判定通过/失败。验收由外部冻结的独立验收程序执行。\n")
    return directory / "run_curiosity_trial.py"


def run(directory):
    protocol = read_json(directory / "protocol.json", {})
    root = resolve_workspace(directory / "workspace", "curious", protocol["persona"])
    with RootLease(root):
        if protocol.get("optional_capabilities"):
            adapter = HERE / "runtime-src/artificial_life/research_adapter.py"
            atomic_write_json(root / "config/activity-plugins.json", {"version": 1, "plugins": [
                {"id": "public_knowledge", "description": "可选：真实检索公开百科，或读取指定标题的文章摘录。operation为search/read，language为en/zh，query为自主选择的检索词或准确标题。返回来源URL、时间及实际内容；搜索片段不等于读过全文。",
                 "read_only": True, "command": [sys.executable, str(adapter), "research"], "timeout": 25,
                 "arguments": {"operation": "string", "language": "string", "query": "string"}},
                {"id": "numeric_calculation", "description": "可选：真实计算自主指定的数值表达式，支持算术、pi/e及sqrt/log/log10/sin/cos/tan/exp/floor/ceil/abs/min/max。返回计算结果；不是现实测量或实际效果验证。",
                 "read_only": True, "command": [sys.executable, str(adapter), "calculate"], "timeout": 10,
                 "arguments": {"expression": "string"}},
                {"id": "local_game", "description": "可选娱乐：实际运行井字棋规则引擎，你执X，自主选择落子，程序对手执O。board为九格字符串（空格用.），move为0到8合法空格编号。返回实际双方落子、棋盘和胜负；可依结果再决定下一步。不代表玩过外部游戏应用。",
                 "read_only": True, "command": [sys.executable, str(adapter), "play"], "timeout": 10, "accepts_input": True,
                 "arguments": {"board": "string", "move": "integer"}}
            ]})
        agent = load_agent(root, harness=True, heartbeat_interval=timedelta(seconds=60))
        service = PluginService(agent)
        host = CodexHost(root, timeout=600, model=protocol["model"], reasoning_effort=protocol["reasoning_effort"])
        life = Lifecycle(service, host, interval=60, retry=60, mode="continuous")
        server = create_server(service, WebUIConfig(port=protocol.get("web_port", 0), title="自主测试 · 好奇宝宝 · GPT-5.6-Luna / medium"))
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        initial = {"activities": len(agent.activities.all()), "goals": len(agent.runtime.goals.all()),
                   "schedule": len(agent.runtime.schedule.all()), "user_records": len(agent.raw.user.records()),
                   "work_artifacts": len(list((root / "works").rglob("*.md"))),
                   "prefixes": {p.relative_to(root).as_posix(): {"length": p.stat().st_size, "sha256": digest(p)}
                                for p in (root / "timeline").rglob("*.jsonl")}}
        if (root / "config/activity-plugins.json").exists():
            initial["capabilities_sha256"] = digest(root / "config/activity-plugins.json")
        atomic_write_json(directory / "initial.json", initial)
        start_mono = time.monotonic()
        started = datetime.now(timezone.utc)
        deadline = started + timedelta(seconds=protocol["duration_seconds"])
        status = {"status": "running", "pid": os.getpid(), "root": str(root),
                  "url": f"http://127.0.0.1:{server.server_address[1]}/", "started_at": started.isoformat(),
                  "deadline_at": deadline.isoformat(), "started_local": started.astimezone(LOCAL).isoformat(),
                  "deadline_local": deadline.astimezone(LOCAL).isoformat(), **host.status(), "mode": "continuous"}
        atomic_write_json(directory / "process.json", status)
        service.runner.on_results = lambda results: service.structure_get()
        service.runner.start()
        life.start()
        error = None
        try:
            # One wall-clock wait. No business-state reads, model observer or fixture messages.
            threading.Event().wait(max(0, start_mono + protocol["duration_seconds"] - time.monotonic()))
        except BaseException as exc:
            error = f"{type(exc).__name__}: {exc}"
        finally:
            life.stop()
            service.runner.stop()
            server.shutdown()
            server.server_close()
            server_thread.join(5)
        final = {"collection_count": 1, "collected_at": stamp(), "elapsed_seconds": time.monotonic()-start_mono,
                 "root": str(root), "error": error, "state": service.state(), "snapshot": service.structure_get(),
                 "health": {"lifecycle": life.status(), "runner_last_error": service.runner.last_error}}
        atomic_write_json(directory / "final.json", final)
        atomic_write_json(directory / "process.json", {**status, "status": "finished", "finished_at": stamp(),
                          "collection_count": 1})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--seconds", type=int, default=10800)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if args.prepare:
        print(prepare(directory, args.seconds))
    else:
        run(directory)


if __name__ == "__main__":
    main()
