"""Fixed cold-memory recall checks. No models, semantic grading or long run."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil

from artificial_life import PersistentLifeAgent, TestClock
from artificial_life.memory import RawPointer
from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import HarnessProvider, PluginService
from artificial_life.storage import atomic_write_json
from artificial_life.text_tree import TextTree, TextTreeStore, TreeNode

NOW = datetime(2026, 10, 24, 8, tzinfo=timezone.utc)
OLD = datetime(2025, 9, 14, 8, tzinfo=timezone.utc)


class NoModel(HarnessProvider):
    def generate(self, *args, **kwargs): raise AssertionError("Recall acceptance cannot call a model")
    def plan(self, *args, **kwargs): raise AssertionError("Recall acceptance cannot call a model")
    def summarize(self, *args, **kwargs): raise AssertionError("Recall acceptance cannot call a model")


def service(root, now=NOW):
    return PluginService(PersistentLifeAgent(root, clock=TestClock(now), provider=NoModel()))


def corpus(root):
    agent = PersistentLifeAgent.initialize(root, clock=TestClock(NOW), provider=NoModel())
    cases, trees = [], {kind: [] for kind in ("activity", "temporal", "conversation")}
    specs = [
        ("activity", "archive-a", "青岚港钟楼校对暗号", "cedar-704", "self", None),
        ("activity", "archive-b", "折页河灯复核批号", "amber-218", "self", None),
        ("temporal", "day:2025-09-14", "断桥观测站交接编号", "cobalt-593", "self", None),
        ("conversation", "episode:old-radio", "旧收音机名字", "望潮匣", "user", "archive-chat"),
        (None, None, "parcel_archive_R4", "parcel-482", "user", "archive-chat"),
        (None, None, "maintenance_room_Z31", "key-903", "self", None),
    ]
    for index, (kind, node_id, query, answer, context_kind, conversation) in enumerate(specs):
        stream = "user" if context_kind == "user" else "agent"
        text = f"{query}：{answer}。固定离线测试条目。"
        record = agent.raw.store(stream).append(recorded_at=OLD+timedelta(minutes=index),
            kind="dialogue" if stream == "user" else "execution_result", role=stream,
            text=text, activity_id=node_id if kind == "activity" else None, conversation_id=conversation)
        if kind:
            trees[kind].append(TreeNode(node_id, query, status="completed" if kind == "activity" else "final",
                final_summary=text, raw_pointer=RawPointer(stream, record.record_id, record.record_id),
                start_time=OLD+timedelta(minutes=index), metadata={"summary_source_refs": [record.record_id],
                **({"kind": "episode", "conversation_id": conversation} if kind == "conversation" else {})}))
        cases.append(dict(name=query, query=query, answer=answer, context_kind=context_kind,
            conversation_id=conversation, memory_type=kind or ("conversation" if conversation else "mixed"),
            source_ref=f"node:{node_id}" if node_id else f"raw:{stream}:{record.record_id}", payload=text,
            raw_fallback=kind is None))
    # Same query, wrong conversation: this answer must never leak into User retrieval.
    wrong = agent.raw.user.append(recorded_at=OLD+timedelta(minutes=10), kind="dialogue", role="user",
        text="旧收音机名字 WRONG-EXTERNAL parcel_archive_R4 WRONG-EXTERNAL", conversation_id="other-chat")
    trees["conversation"].append(TreeNode("episode:other", "旧收音机名字", final_summary=wrong.text,
        start_time=OLD, raw_pointer=RawPointer("user", wrong.record_id, wrong.record_id),
        metadata={"kind": "episode", "conversation_id": "other-chat", "summary_source_refs": [wrong.record_id]}))
    for day in (22, 23, 24):
        at = NOW.replace(day=day)
        record = agent.raw.agent.append(recorded_at=at, kind="execution", role="agent", text=f"recent_day_noise_{day}")
        trees["temporal"].append(TreeNode(f"day:2026-10-{day}", f"recent_day_{day}", summary=record.text,
            raw_pointer=RawPointer("agent", record.record_id, record.record_id), metadata={"summary_source_refs": [record.record_id]}))
    # Exclude the targets naturally through the real recent-record/episode budgets.
    for index in range(60):
        at = NOW-timedelta(minutes=60-index)
        record = agent.raw.user.append(recorded_at=at, kind="dialogue", role="user", text=f"recent_user_noise_{index}", conversation_id="archive-chat")
        agent.raw.agent.append(recorded_at=at, kind="dialogue", role="agent", text=f"recent_agent_noise_{index}", conversation_id="archive-chat")
        if index >= 54:
            trees["conversation"].append(TreeNode(f"episode:recent-{index}", f"recent_episode_{index}", summary=record.text,
                start_time=at, raw_pointer=RawPointer("user", record.record_id, record.record_id),
                metadata={"kind": "episode", "conversation_id": "archive-chat", "summary_source_refs": [record.record_id]}))
    for kind, nodes in trees.items():
        TextTreeStore(root/f"memory/trees/{kind}.md", kind, kind).save(TextTree(kind, kind, nodes))
    return cases


def serialize(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def check_case(root, case, now=NOW):
    svc = service(root, now)  # fresh objects reload the saved files for every case
    context_args = dict(kind=case["context_kind"])
    if case.get("conversation_id"):
        context_args["conversation_id"] = case["conversation_id"]
    baseline = svc.call("context_get", context_args)
    search_args = dict(query=case["query"], memory_type=case["memory_type"])
    if case.get("conversation_id"):
        search_args["conversation_id"] = case["conversation_id"]
    found = svc.call("memory_search", search_args)
    injected = svc.call("context_get", {**context_args, "query": case["query"]})["working"]["retrieved_memory"]
    known = {f"node:{n.node_id}" for tree in (svc.agent.activities.tree, svc.agent.temporal.tree, svc.agent.conversations.tree) for n in tree.nodes.values()}
    known |= {f"raw:{stream}:{r.record_id}" for stream in ("agent", "user") for r in svc.agent.raw.store(stream).records()}
    base_text, found_text = serialize(baseline), serialize(found)
    checks = dict(target_absent_from_default_context=case["answer"] not in base_text and case["payload"] not in base_text,
        answer_not_in_query=case["answer"] not in case["query"], target_exists_on_disk=case["source_ref"] in known,
        expected_source_recalled=case["source_ref"] in found["source_refs"], answer_recalled=case["answer"] in found_text,
        injected_into_query_context=case["source_ref"] in injected["source_refs"] and case["answer"] in serialize(injected),
        source_refs_resolve=bool(found["source_refs"]) and all(ref in known for ref in found["source_refs"]),
        conversation_isolation=not case.get("conversation_id") or "WRONG-EXTERNAL" not in found_text)
    if case.get("raw_fallback"):
        checks["raw_fallback_used"] = found["raw_fallback"] is True
    if case["context_kind"] == "user":
        class ReplyProbe:
            name = "offline-request-probe"
            request = None
            initial_request = None
            def run(self, request, cancel):
                self.request = request
                if self.initial_request is None:
                    self.initial_request = json.loads(json.dumps(request))
                    return {"tool_calls": [{"capability": "memory.search", "arguments_json": json.dumps({
                        "query": case["query"], "memory_type": case["memory_type"]}, ensure_ascii=False)}]}
                return dict(name="", goal="", body="", reply="固定脚本确认。", steps=[])
        probe = ReplyProbe()
        lifecycle = Lifecycle(svc, probe)
        svc.call("dialogue_begin", {"text": case["query"], "conversation_id": case["conversation_id"]})
        lifecycle.dialogue.tick()
        initial = probe.initial_request["context"]["working"]["retrieved_memory"]
        checks["initial_context_does_not_auto_search"] = not initial["source_refs"] and case["answer"] not in serialize(probe.initial_request)
        delivered = probe.request["tool_history"][0]["result"]
        checks["delivered_to_reply_host"] = case["source_ref"] in delivered["source_refs"] and case["answer"] in serialize(delivered)
    return dict(name=case["name"], query=case["query"], expected_source=case["source_ref"], checks=checks,
                status="passed" if all(checks.values()) else "failed")


def fixed_suite(root):
    cases = corpus(root)
    atomic_write_json(root.parent/"fixed-cases.json", {"cases": cases})
    results = [check_case(root, case) for case in cases]
    missing = service(root).call("memory_search", {"query": "unknown_entry_K77", "memory_type": "mixed"})
    results.append(dict(name="不存在的条目不伪造召回", checks={"empty_result": not missing["summary_nodes"] and not missing["raw_records"] and not missing["source_refs"]},
                        status="passed" if not missing["summary_nodes"] and not missing["raw_records"] and not missing["source_refs"] else "failed"))
    return results


def memory_hashes(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/"memory").glob("*") if p.is_file()}


def existing_suite(source, target, count=3):
    before = memory_hashes(source)
    target.mkdir(parents=True)
    # Only copies are opened by the runtime; original memory is never changed.
    for name in ("memory", "plans", "state", "timeline", "timers", "contexts"):
        if (source/name).is_dir(): shutil.copytree(source/name, target/name)
    shutil.copy2(source/"manifest.json", target/"manifest.json")
    facts = sorted([json.loads(line) for p in (target/"timeline").rglob("*.jsonl")
        for line in p.read_text(encoding="utf-8").splitlines() if line], key=lambda e:e["seq"])
    now = datetime.fromisoformat(facts[-1]["occurred_at"].replace("Z", "+00:00"))
    svc = service(target, now)
    baseline = serialize(svc.call("context_get", {"kind": "self"}))
    cases = []
    for fact in facts:
        if fact["event_type"] != "lifecycle.artifact_committed": continue
        data = fact["payload"]
        node = svc.agent.activities.tree.nodes[data["activity_id"]]
        payload = node.final_summary or node.live_summary or node.summary
        if data["sha256"] in payload and data["sha256"] not in baseline and payload not in baseline:
            cases.append(dict(name=node.title, query=node.title, answer=data["sha256"], payload=payload,
                              context_kind="self", memory_type="activity", source_ref=f"node:{node.node_id}"))
        if len(cases) == count: break
    results = [check_case(target, case, now) for case in cases]
    enough = len(cases) == count
    unchanged = before == memory_hashes(source)
    return dict(status="passed" if enough and unchanged and all(r["status"]=="passed" for r in results) else "failed",
                requested_cases=count, tested_cases=len(cases), original_memory_unchanged=unchanged, cases=results)


def run(output, existing=None):
    output.mkdir(parents=True, exist_ok=False)
    fixed = fixed_suite(output/"fixed-fixture")
    production = {engine: existing_suite(existing/engine, output/"existing-copies"/engine) for engine in ("codex", "api")} if existing else {}
    report = dict(status="passed" if all(r["status"]=="passed" for r in fixed) and all(r["status"]=="passed" for r in production.values()) else "failed",
        applicable_engines=["codex", "api"], scope="Shared production PluginService memory_search and query-context path; neither Host is launched.",
        model_calls=0, production_rerun=False, synthetic_cases=fixed, existing_memory=production,
        limitation="Deterministic lexical/identifier recall and provenance checks; semantic relevance and actual model use remain user-reviewed.")
    atomic_write_json(output/"memory-recall-report.json", report)
    status_label = {"passed": "通过", "failed": "未通过"}
    lines=["# Memory召回测试报告", "", f"自动检查结果：{status_label[report['status']]}。模型调用0次，未重新运行1.5小时生产。", "",
           "使用两版共用的真实memory_search接口及带query的上下文构建接口。每个用例先重新从文件加载，再确认目标值和源条目正文不在默认上下文中；查询本身不包含目标答案。", "",
           "固定样本包括旧活动摘要、旧时间摘要、旧会话摘要、仅在Raw的条目、跨会话干扰和不存在的条目。检查正确内容及来源是否召回、是否进入查询上下文；会话用例还用固定Host探针确认用户消息经Lifecycle后确实把召回数据交给回复执行器，不调用模型。", "",
           "| 固定用例 | 结果 | 未通过项 |", "| --- | --- | --- |"]
    for row in fixed:
        lines.append(f"| {row['name']} | {status_label[row['status']]} | {'、'.join(k for k,v in row['checks'].items() if not v) or '无'} |")
    for engine, group in production.items():
        lines += ["", f"## 已有{engine}记忆副本：{group['tested_cases']}/{group['requested_cases']}条", "",
                  "从旧产物按提交顺序挑选默认上下文未包含的条目，以已保存作品的文件指纹作为精确验证值。原始memory保持不变。", "",
                  "| 条目（原活动标题） | 结果 | 未通过项 |", "| --- | --- | --- |"]
        for row in group["cases"]:
            lines.append(f"| {row['name'].replace('|','／')} | {status_label[row['status']]} | {'、'.join(k for k,v in row['checks'].items() if not v) or '无'} |")
    lines += ["", "用户侧仍需评判：真实提问下语义是否相关、背景是否充分、模型是否能自然使用召回内容。本测试不评价这些主观项目，也不证明任意同义改写都能召回。", ""]
    (output/"memory-recall-report.zh-CN.md").write_text("\n".join(lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--existing-run", type=Path)
    args=parser.parse_args()
    result=run(args.output.resolve(), args.existing_run.resolve() if args.existing_run else None)
    print(json.dumps({"status":result["status"],"fixed_cases":len(result["synthetic_cases"]),"existing_memory":{e:{k:v[k] for k in ('status','tested_cases','original_memory_unchanged')} for e,v in result['existing_memory'].items()},"failed_fixed":[r['name'] for r in result['synthetic_cases'] if r['status']!='passed']},ensure_ascii=False))
    raise SystemExit(0 if result["status"]=="passed" else 1)
