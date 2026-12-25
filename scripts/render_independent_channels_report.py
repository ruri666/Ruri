"""Render deterministic final JUnit evidence; no model or prose assessment."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

REQUIRED = {
    "test_pending_user_never_interrupts_autonomous_model": "自主调用阻塞时仍能完成对话，且不被对话取消",
    "test_blocked_dialogue_cannot_block_autonomous_completion": "对话阻塞时自主成果仍能提交",
    "test_autonomous_pause_does_not_cancel_or_change_dialogue_state": "自主暂停不修改对话运行状态",
    "test_dialogue_pause_and_cancel_never_change_autonomous_schedule": "对话暂停和取消不改变自主日程",
    "test_failed_dialogue_does_not_block_autonomous_model_or_commit": "对话失败不阻止自主执行",
    "test_bidirectional_committed_context_and_conversation_isolation": "双向已提交信息可见，未提交内容和其他会话不泄漏",
    "test_user_task_is_committed_context_not_an_automatic_priority_plan": "用户需求成为规划上下文，不直接插入优先活动",
    "test_schedule_order_not_user_task_flag_decides_execution": "按模型已提交日程执行，不按用户任务标记抢占",
    "test_scheduler_heartbeat_wakes_only_when_due_without_calling_model": "心跳只唤醒到期工作，空闲不调用模型",
    "test_environment_events_cannot_pick_activity_in_host_mode": "环境事件仅记录观察，不自动决定活动",
    "test_both_background_workers_run_without_preemption": "两后台线程能同时运行，互不抢占",
    "test_direct_and_streaming_dialogue_release_autonomous_lock[False]": "同步回复不在模型调用期间占用自主写锁",
    "test_direct_and_streaming_dialogue_release_autonomous_lock[True]": "流式回复不在模型调用期间占用自主写锁",
    "test_fixed_cold_memory_recall_without_model_or_network": "固定冷记忆召回回归通过",
    "test_dsh_final_artifact_scenario_without_model": "DSH离线适配及插件协作合同通过",
}


def render(folder, supplements=()):
    tree = ET.parse(folder/"unit-results.xml")
    baseline = list(tree.iter("testcase"))
    merged = {(case.attrib.get("classname"),case.attrib["name"]):case for case in baseline}
    sources = [folder/"unit-results.xml"]
    for source in supplements:
        sources.append(source)
        for case in ET.parse(source).iter("testcase"):
            key = (case.attrib.get("classname"),case.attrib["name"])
            if key not in merged:
                raise ValueError("Supplement must recheck an existing test")
            merged[key] = case
    cases = list(merged.values())
    by_name = {case.attrib["name"]:case for case in cases}
    passed = lambda case: not any(case.find(kind) is not None for kind in ("failure", "error", "skipped"))
    checks = {label:name in by_name and passed(by_name[name]) for name,label in REQUIRED.items()}
    failures = [case.attrib["name"] for case in cases if not passed(case)]
    report = {"status":"passed" if cases and not failures and all(checks.values()) else "failed",
              "acceptance_side":"agent", "user_acceptance":"pending", "real_model_calls":0,
              "tests":len(cases),"failed_or_skipped":failures,"checks":checks,
              "junit_sha256":hashlib.sha256((folder/"unit-results.xml").read_bytes()).hexdigest()}
    report["baseline_failures"] = [case.attrib["name"] for case in baseline if not passed(case)]
    report["evidence_sources"] = [{"path":str(p), "sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in sources]
    report["supplemental_rechecks"] = len(supplements)
    (folder/"自动验收.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    lines = ["# 对话与自主生命周期分离：验收报告", "",
             f"客观验收：{'通过' if report['status']=='passed' else '未通过'}。用户侧：待验收。",
             f"固定离线测试共{len(cases)}项；失败或跳过{len(failures)}项。真实生产模型调用：0次。",
             "程序读取最终JUnit、状态文件和事实记录；不使用模型评价正文、摘要或体验。", "",
             "| 核心验收项目 | 结果 |", "|---|---|"]
    lines += [f"| {name} | {'通过' if ok else '失败'} |" for name,ok in checks.items()]
    if supplements:
        lines += ["", f"原全量回归有{len(report['baseline_failures'])}项失败，旧优先任务断言修正后补验通过；本报告按测试标识合并最终结果。原始失败JUnit和日志保持不变。",
                  *[f"- [补验JUnit]({p.name})" for p in supplements]]
    lines += ["", "[完整测试日志](tests.log) · [机器验收JSON](自动验收.json) · [JUnit](unit-results.xml) · [保留的测试产物](test-roots)", "",
              "[执行前固定标准与用户评审条目](执行前固定验收标准.md)", "",
              "## 用户一次性评审", "", "| 项目 | 分数1–5 | 备注 |", "|---|---|---|",
              "| 两个执行通道的独立方式是否符合预期 | 待用户评分 | |",
              "| 对话对自主活动的了解程度是否适当 | 待用户评分 | |",
              "| 对话影响后续自主规划的方式是否合理 | 待用户评分 | |",
              "| 模型决策与日程、心跳执行的分工是否清楚 | 待用户评分 | |", "",
              "本轮没有重跑旧长场景或真实模型。测试中的内容来自显式Mock/本地进程夹具，不能据此认定真实模型的自主选择或交互质量已通过用户验收。", ""]
    (folder/"人类验收报告.md").write_text("\n".join(lines),encoding="utf-8")
    return report


if __name__ == "__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--run",required=True,type=Path)
    parser.add_argument("--supplement",action="append",type=Path,default=[])
    args=parser.parse_args()
    report=render(args.run.resolve(),[p.resolve() for p in args.supplement])
    print(json.dumps(report,ensure_ascii=False))
    raise SystemExit(0 if report["status"] == "passed" else 1)
