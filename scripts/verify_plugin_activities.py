"""Bounded real Codex scenario; collect once and verify persisted artifacts only.

No LLM prose grading, live progress inspection, HTTP health polling or retries.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from artificial_life.host import CodexHost, validate_result
from artificial_life.dsh_host import DSHHost, parse_events
from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import PluginService, load_agent
from artificial_life.storage import atomic_write_json, read_json
from artificial_life.text_tree import TextTreeStore
from artificial_life.timeline import RawTimeline

REPO = Path(__file__).resolve().parents[1]


def configure(root):
    script = REPO / "scripts/fixtures/video_research_plugin.py"
    entries = [
        dict(id="videos.search", description="按query搜索本地视频资料库。港口、雨夜、书店可命中，返回items和来源链接。不是在线B站。",
             read_only=True, arguments={"query": "string"}, command=[sys.executable, "-X", "utf8", str(script), "search"]),
        dict(id="research.notes", description="把前序视频检索结果整理为写作参考。必须用input_from_step接收videos.search结果。",
             read_only=True, accepts_input=True, arguments={"topic": "string"}, command=[sys.executable, "-X", "utf8", str(script), "notes"]),
    ]
    atomic_write_json(root / "config/activity-plugins.json", {"version": 1, "plugins": entries})


class BudgetHost:
    name = "codex-cli"

    def __init__(self, root, engine="codex"):
        self.host = DSHHost(root, timeout=180) if engine == "dsh" else CodexHost(root, timeout=180)
        self.name = self.host.name
        self.budget = 3 if engine == "dsh" else 2
        self.calls = 0

    def run(self, request, cancel):
        if self.calls >= self.budget:
            raise RuntimeError("Fixed scenario model-call budget exhausted")
        self.calls += 1
        request = {**request, "execution_limits": {"plan_steps": 3, "body_max_chars": 400,
                   "autonomous_objective": "作为轻小说作家，为港口雨夜场景自主搜集本地视频参考；先借助已注册能力检索并整理，再写100到200字的片段。整轮恰好3个步骤，插件协作处理资料，最后一步创作。"}}
        return self.host.run(request, cancel)


def produce(run, engine="codex"):
    root = run / engine
    start = time.monotonic()
    service = life = host = None
    error = None
    try:
        configure(root)
        service = PluginService(load_agent(root, harness=True))
        host = BudgetHost(root, engine) if engine == "dsh" else BudgetHost(root)
        life = Lifecycle(service, host, interval=1)
        # Fixed fixture schedule, not observations or acceptance checks.
        for _ in range(4):
            life.tick()
            time.sleep(1.1)
        if engine == "dsh":
            # A single fixture input, after autonomous work; not a progress query.
            service.dialogue_begin("请仅回复收到两个字，不创建任务。", "fixed-dsh-review")
            life.dialogue.tick()
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if life:
            life.save(enabled=False, phase="scenario_finished")
        atomic_write_json(run / "生产结束.json", {"error": error, "model_calls": host.calls if host else 0,
            "elapsed_seconds": time.monotonic()-start, "finished_at": datetime.now(timezone.utc).isoformat()})


def verify(run, engine="codex"):
    root = run / engine
    label = "DeepSeek Harness" if engine == "dsh" else "Codex"
    expected_calls = 3 if engine == "dsh" else 2
    checks, details = {}, {}

    def check(name, function):
        try:
            checks[name] = bool(function())
        except Exception as exc:
            checks[name] = False
            details[name] = f"{type(exc).__name__}: {exc}"

    final = read_json(run / "最终收集.json", {})
    done = read_json(run / "生产结束.json", {})
    runs = sorted((root / "runtime/executions").glob("*"))
    requests = [read_json(p / "request.json", {}) for p in runs]
    plans = [p for p, r in zip(runs, requests) if r.get("kind") == "plan"]
    tree = TextTreeStore(root / "memory/trees/activity.md", "activity", "Activity Memory").load()
    nodes = list(tree.nodes.values())
    receipts = [(p, read_json(p, {})) for p in (root / "works/plugin-activities").glob("*/调用回执.json")]
    events = list(RawTimeline(root / "timeline").scan())
    works = list((root / "works/autonomous").glob("*.md"))
    check("生产正常且不超过40分钟", lambda: not final.get("error") and not done.get("error") and 0 < final["elapsed_seconds"] <= 2400)
    check(f"真实{label}调用符合预算且均完成", lambda: len(runs) == done["model_calls"] == expected_calls and all((p/"result.json").is_file() for p in runs))
    codex_events = [json.loads(line) for p in runs if (p/"events.jsonl").exists() for line in (p/"events.jsonl").read_text(encoding="utf-8").splitlines() if line]
    check(f"{label}未直接执行工具", lambda: not any(e.get("type") == "tool_call" or e.get("item", {}).get("type") in {"command_execution", "mcp_tool_call", "web_search", "file_change"} for e in codex_events))
    if engine == "dsh":
        check("真实headless终态和单步事件完整", lambda: all(parse_events(p/"events.jsonl", r) for p, r in zip(runs, requests)))
        check("局部overlay禁用额外工具及标题模型", lambda: all({entry["id"] for entry in json.loads((p/"execution.patch.yml").read_text(encoding="utf-8")) if entry.get("disabled") is True} >= {"session-title-llm", "tool-subagent", "tool-web", "tool-pwsh", "tool-fs", "llm-retry"} for p in runs))
    check("计划可见两个能力和参数", lambda: len(plans) == 1 and {c["id"] for c in read_json(plans[0]/"request.json", {})["plugin_capabilities"]} == {"videos.search", "research.notes"})
    check("回执动作与模型计划一致", lambda: len(receipts) == 2 and sorted((r["action"] for _, r in receipts), key=lambda a: a["step"]) == sorted(read_json(plans[0]/"result.json", {})["plugin_actions"], key=lambda a: a["step"]))
    check("仅在结束后收集一次", lambda: final.get("collection_count") == 1 and bool(done.get("finished_at")) and datetime.fromisoformat(final["collected_at"]) >= datetime.fromisoformat(done["finished_at"]))
    check("模型响应符合结构合同", lambda: all(validate_result(read_json(p/"result.json", {}), r) for p, r in zip(runs, requests)))
    check("自主活动全部完成", lambda: len(nodes) == 4 and all(n.status == "completed" for n in nodes))
    if engine == "codex":
        check("自主周期无用户消息", lambda: not any(p.read_text(encoding="utf-8").strip() for p in (root/"memory").glob("raw/user_raw_dialogue.jsonl")))
    else:
        check("计划无用户消息且日程为自主活动", lambda: len(plans) == 1 and not read_json(plans[0]/"request.json", {}).get("message") and all(b["metadata"].get("autonomous") is True for b in read_json(root/"plans/schedule.json", {})["schedule"]))
        replies = [read_json(p/"result.json", {}) for p, r in zip(runs, requests) if r.get("kind") == "reply"]
        raw_user = [json.loads(line) for p in (root/"memory").glob("raw/user_raw_dialogue.jsonl") for line in p.read_text(encoding="utf-8").splitlines() if line]
        check("一次简单用户请求按合同回复且未新增任务", lambda: len(replies) == 1 and replies[0]["reply"] == "收到" and not replies[0]["steps"] and len(nodes) == 4 and bool(raw_user))
        turns = [read_json(p, {}) for p in (root/"contexts/turns").glob("*.json")]
        check("用户回复实际提交且无遗留pending", lambda: len(turns) == 1 and turns[0].get("status") == "committed" and not any(t.get("status") == "pending" for t in turns))
    check("两个插件真实回执对应已完成活动", lambda: len(receipts) == 2 and {r["capability"] for _, r in receipts} == {"videos.search", "research.notes"} and all(tree.nodes[r["activity_id"]].status == "completed" for _, r in receipts))
    def integrity():
        for p, r in receipts:
            data = p.with_name("插件原始结果.json")
            if not data.stat().st_size or hashlib.sha256(data.read_bytes()).hexdigest() != r["result_sha256"] or read_json(data, {}) != r["result"]:
                return False
            if read_json(p.with_name("调用请求.json"), {}) != r["request"]:
                return False
        return len(receipts) == 2
    check("请求和结果指纹一致", integrity)
    def cooperation():
        by_id = {r["capability"]: r for _, r in receipts}
        first, second = by_id["videos.search"], by_id["research.notes"]
        return (first["result"]["count"] > 0 and second["request"]["input"] == first["result"] and
                second["action"]["input_from_step"] == first["action"]["step"] and
                second["result"]["source_ids"] == [r["id"] for r in first["result"]["items"]])
    check("第二插件消费第一插件的实际结果", cooperation)
    check("调用事实关联回执", lambda: len([e for e in events if e.event_type == "lifecycle.plugin_completed"]) == 2 and all(any(e.payload.get("receipt") == str(p) and e.payload.get("result_sha256") == r["result_sha256"] for e in events) for p, r in receipts))
    check("三份活动成果存在且非空", lambda: len(works) == 3 and all(p.stat().st_size for p in works))
    check("短文步骤收到插件来源", lambda: len([r for r in requests if r.get("kind") == "work" and len(r.get("plugin_results", [])) == 2]) == 1)
    check("短文遵守400字上限", lambda: all(0 < len(read_json(p/"result.json", {}).get("body", "").strip()) <= 400 for p, r in zip(runs, requests) if r["kind"] == "work"))
    raw_ids = {json.loads(line)["record_id"] for p in (root/"memory").glob("raw/*.jsonl") for line in p.read_text(encoding="utf-8").splitlines() if line}
    check("活动摘要非空且来源有效", lambda: len(nodes) == 4 and all(n.final_summary and n.metadata.get("summary_source_refs") and set(n.metadata["summary_source_refs"]) <= (raw_ids | set(tree.nodes)) for n in nodes))
    check("结构快照存在", lambda: (root/"trees/overview.json").stat().st_size > 0)
    check("无插件执行失败记录", lambda: not list(root.rglob("调用失败.json")))
    check("Timeline校验完整", lambda: bool(events))  # scan verifies checksums and sequence
    report = {"status": "passed" if all(checks.values()) else "failed", "checks": checks, "details": details,
              "user_acceptance": "pending", "model_calls": done.get("model_calls"), "elapsed_seconds": final.get("elapsed_seconds")}
    usage = [e.get("usage", {}) for e in codex_events if e.get("type") == "turn.completed"]
    if engine == "dsh":
        usage = [e["usage"] for e in codex_events if e.get("type") == "status" and e.get("phase") == "step_end" and "usage" in e]
        report["host_usage"] = {key: sum(u.get(field, 0) for u in usage) if all(field in u for u in usage) and usage else None for key, field in
                                (("input_tokens", "inputTokens"), ("cached_input_tokens", "cacheReadTokens"), ("output_tokens", "outputTokens"))}
        report["host_usage"]["completed_turns"] = len(usage)
    else:
        report["host_usage"] = {k: sum(u.get(k, 0) for u in usage) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
        report["host_usage"]["completed_turns"] = len(usage)
        report["codex_usage"] = report["host_usage"]  # existing report readers
    report["engine"] = engine
    atomic_write_json(run/"自动验收.json", report)
    output, memory = run/"工作产出", run/"记忆"
    output.mkdir(exist_ok=True); memory.mkdir(exist_ok=True)
    links = []
    for index, p in enumerate(works, 1):
        node = tree.nodes.get(p.stem)
        name = re.sub(r'[<>:"/\\|?*\n\r]', "_", node.title if node else p.stem)[:70]
        target = output / f"{index:02d}-{name}.md"
        shutil.copy2(p, target); links.append(target)
    for p, r in receipts:
        for name in ("调用请求.json", "插件原始结果.json", "调用回执.json"):
            target = output / f"{r['capability']}-{name}"
            shutil.copy2(p.with_name(name), target); links.append(target)
    for p in (root/"memory").iterdir():
        if p.is_file():
            shutil.copy2(p, memory/p.name)
    for name, target_name in (("activity_tree.md", "活动树.md"), ("schedule_tree.md", "日程树.md")):
        source = root/"trees"/name
        if source.is_file():
            target = output/target_name
            shutil.copy2(source, target); links.append(target)
    if plans:
        plan = read_json(plans[0]/"result.json", {})
        target = output/"自主规划.md"
        target.write_text("\n".join(["# " + plan.get("name", ""), "", plan.get("goal", ""), ""] +
            [f"{i}. {step}" for i, step in enumerate(plan.get("steps", []), 1)]), encoding="utf-8")
        links.append(target)
    if engine == "dsh":
        conversation = [json.loads(line) for p in (root/"memory").glob("raw/*.jsonl") for line in p.read_text(encoding="utf-8").splitlines() if line]
        conversation = sorted([r for r in conversation if r.get("conversation_id") == "fixed-dsh-review"], key=lambda r:r["recorded_at"])
        target = output/"简单用户请求与回复.md"
        target.write_text("\n\n".join(["# 简单用户请求与回复"] + [f"{r['role']}：{r['text']}" for r in conversation]), encoding="utf-8")
        links.append(target)
    usage_text = "，".join(f"{label}：{report['host_usage'][key]:,}" if report['host_usage'][key] is not None else f"{label}：宿主未提供" for label,key in
                          (("输入", "input_tokens"), ("其中缓存输入", "cached_input_tokens"), ("输出", "output_tokens")))
    lines = ["# 插件协作自动验收报告", "", f"客观验收：{'通过' if report['status']=='passed' else '未通过'}；用户验收：待评分。",
             f"耗时：{report['elapsed_seconds']:.1f} 秒（上限2400秒）；真实{label}调用：{report['model_calls']} 次。",
             f"{label}记录的token：{usage_text}。该统计仅覆盖本次生产子进程，不含开发和主会话。",
             "本轮为固定离线视频资料库，未访问真实B站；脚本不评价正文、摘要或记忆质量。", "", "| 客观检查 | 结果 |", "|---|---|"]
    lines += [f"| {name} | {'通过' if ok else '失败'} |" for name, ok in checks.items()]
    lines += ["", "## 工作产出", ""] + [f"- [{p.name}]({p.relative_to(run).as_posix()})" for p in links]
    lines += ["", "[记忆目录](记忆)：活动记忆记录活动树和来源，Raw记录执行事实，时间记忆记录时间段摘要；Core为人格等背景，User Core为用户稳定信息。", "",
              "[用户一次性评分表](用户评分表.md)：所有主观项目待用户验收。", ""]
    review = run/"用户评分表.md"
    if not review.exists():
        review.write_text("\n".join(["# 用户一次性评分表", "", "客观检查不代替用户验收。1分不满意，5分满意；请结合人类验收报告中的产物链接统一评审。", "",
            "| 项目 | 分数 | 备注 |", "|---|---|---|", "| 自主目标与活动安排是否合理 | 待评分 | |", "| 插件选择与先后顺序是否合理 | 待评分 | |",
            "| 资料搜索与整理是否有用 | 待评分 | |", "| 短文质量和资料使用是否准确 | 待评分 | |", "| 产出与记忆是否清楚易找 | 待评分 | |",
            *( ["| 简单用户交互是否符合预期 | 待评分 | |"] if engine == "dsh" else []), ""]), encoding="utf-8")
    (run/"人类验收报告.md").write_text("\n".join(lines), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--engine", choices=["codex", "dsh"], default="codex")
    args = parser.parse_args()
    run = args.run.resolve()
    if args.worker:
        produce(run, args.engine); return
    if args.verify_only:
        print(json.dumps(verify(run, args.engine), ensure_ascii=False)); return
    run.mkdir(parents=True, exist_ok=False)
    shutil.copy2(REPO/"docs"/("dsh_acceptance.md" if args.engine == "dsh" else "plugin_activity_acceptance.md"), run/"执行前固定验收标准.md")
    started = time.monotonic()
    error = None
    with (run/"生产日志.txt").open("wb") as log:
        process = subprocess.Popen([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--worker", "--engine", args.engine, "--run", str(run)],
            stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            process.wait(timeout=2390)
            if process.returncode:
                error = f"Worker exited {process.returncode}"
        except subprocess.TimeoutExpired:
            error = "40-minute deadline exceeded"
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait()
    atomic_write_json(run/"最终收集.json", {"error": error, "elapsed_seconds": time.monotonic()-started,
                      "collected_at": datetime.now(timezone.utc).isoformat(), "collection_count": 1})
    try:
        report = verify(run, args.engine)
    except Exception as exc:
        report = {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "user_acceptance": "pending"}
        atomic_write_json(run/"自动验收.json", report)
        (run/"人类验收报告.md").write_text(f"# 验收未通过\n\n{report['error']}\n\n原始失败证据已保留。用户验收待评分。\n", encoding="utf-8")
    print(json.dumps({"run": str(run), **report}, ensure_ascii=False))


if __name__ == "__main__":
    main()
