"""Render a Chinese artifact-acceptance report without reading creative prose."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


CHECKS = {
    "all_actions": ("预定测试步骤有记录", "布置任务、标题回忆、暂停、恢复和重启均有执行记录。"),
    "artifact_hashes": ("作品文件与提交记录一致", "逐个计算文件指纹（SHA256），与原始提交记录一致，文件非空。"),
    "autonomous_complete": ("自主活动完成数量达标", "至少两轮自主活动树在保存的状态中记录为完成。"),
    "final_user_note": ("便签的明确格式要求满足", "最后一步作品的标题行包含“晴雨灯”；正文为80–160个非空白字符（含标点），包含“出门前记得带伞”。"),
    "four_structures": ("四类结构存在", "记忆树（活动、时间）、活动树、日程树和心跳记录均有内容。"),
    "no_execution_failures": ("没有生命周期执行失败记录", "本轮时间线中没有 lifecycle.step_failed 事件。"),
    "no_final_errors": ("最终状态未报告错误", "保存的生命周期和心跳状态中没有最后错误。"),
    "no_pending_turn": ("没有遗留待回复消息", "保存的对话轮次中没有处于pending状态的记录。"),
    "paused_reply": ("对暂停消息有指定回复", "对应回复中包含“暂停收到”；这里只核对指定文字。"),
    "real_90_minutes": ("原运行时长达到1.5小时", "原始运行报告记录的持续时间不少于5400秒；本次没有重新计时运行。"),
    "recall_title": ("标题回忆的指定答案存在", "第二次回复中包含“晴雨灯”；不评价回答是否自然。"),
    "required_files": ("必需文件存在且非空", "原始对话、活动/时间/会话记忆、日程、状态和结构总览文件均已保存。"),
    "runtime_sources_unchanged_since_start": ("核心源码修改时间检查通过", "没有发现核心Python源码的文件修改时间晚于本轮启动时间。"),
    "summaries_present": ("摘要产物存在", "保存的记忆节点中存在非空摘要。"),
    "summary_refs_resolve": ("摘要来源编号可以找到", "来源编号及原始记录指针的首尾编号，可在保存的记忆或原始记录中找到。"),
    "summary_source_attributes": ("摘要包含来源属性", "每个有摘要内容的节点都包含来源引用或原始记录指针。"),
    "three_real_heartbeats": ("心跳记录数量达标", "保存的记录中至少有三次实际心跳。"),
    "three_replies": ("回复数量符合测试安排", "固定测试对话中保存了恰好三条agent回复。"),
    "timeline_integrity": ("时间线文件完整", "事件可以解析、校验和正确，序号从1开始连续。"),
    "user_task_complete": ("用户任务有完成记录", "至少一轮用户任务活动树在保存的状态中记录为完成。"),
}
HISTORY = {
    "autonomous_before_user": ("用户发任务前已经有自主作品", "原运行脚本记录：首次用户任务到来前已经有作品文件。"),
    "history_append_only": ("重启前历史前缀保留", "原运行脚本记录：此前保存的Raw对话和Timeline文件前缀未被覆盖。"),
    "pause_no_work": ("暂停期间没有新增作品", "原运行脚本记录：暂停前后作品文件列表一致。"),
    "restart_due_preserved": ("重启后唤醒时间保留", "原运行脚本记录：重启前后的下一次唤醒时间一致。"),
}


def render(run_dir: Path):
    source = run_dir / "final-artifact-acceptance.json"
    report = json.loads(source.read_text(encoding="utf-8"))
    engines = ("codex", "api")
    details = report["agent_acceptance"]
    label = {True: "通过", False: "未通过"}
    verdict = "两版均通过客观自动检查；用户侧仍待评审。" if all(details[e]["status"] == "passed" for e in engines) else "存在未通过的自动检查，请查看下表及失败项。"
    lines = ["# 两版验收报告（中文版）", "", "## 先看结论", "", verdict, "",
             "本次复用已经运行完的1.5小时产物，只执行离线脚本检查。**没有重新运行1.5小时，没有调用模型评价小说、记忆或摘要的质量。**", "",
             "| 版本 | 原运行时长 | 作品文件 | 有摘要内容的记忆节点 | 自动检查 | 用户评审 |",
             "| --- | --- | ---: | ---: | --- | --- |"]
    for engine in engines:
        item = details[engine]
        title = "Codex版" if engine == "codex" else "纯API版"
        seconds = item["elapsed_seconds"]
        duration = f"{int(seconds // 60)}分{seconds % 60:.2f}秒"
        lines.append(f"| {title} | {duration} | {item['artifact_count']}份 | {item['summary_count']}项 | {'通过' if item['status'] == 'passed' else '未通过'} | 待你评分 |")
    audit_path = run_dir / "completion-audit.json"
    if audit_path.is_file():
        unit = json.loads(audit_path.read_text(encoding="utf-8")).get("unit_tests", {})
        lines += ["", f"完整单元测试：**{unit.get('passed', '未提供')}项通过，{unit.get('failed', '未提供')}项失败**。这是同一套覆盖两版的测试总数。"]
    lines += ["", "“摘要项”指有摘要文本的记忆节点，不是独立文件数量。以上数量和格式通过，并不说明内容质量已通过。", "",
              "## 本次从最终产物重新检查的项目", "", "下面每一项均由固定脚本判定；“通过”只表示满足右侧列出的客观条件。", "",
              "| 检查项目 | Codex版 | API版 | 通过具体表示什么 |", "| --- | --- | --- | --- |"]
    readable = run_dir / "readable-manifest.json"
    if readable.is_file():
        info = json.loads(readable.read_text(encoding="utf-8"))
        intro = ["", "## 更易读的作品和记忆入口", "", "打开[中文命名作品与记忆说明](阅读入口.md)，可按创作标题和步骤阅读作品，不需要识别内部编号。", "",
                 "本轮有摘要内容的节点分布：", "", "| 版本 | 活动摘要节点 | 时间摘要节点 | 会话摘要节点 |", "| --- | ---: | ---: | ---: |"]
        for engine in engines:
            counts = info["engines"][engine]["memory_counts"]
            intro.append(f"| {engine} | {counts['activity']['summarized']} | {counts['temporal']['summarized']} | {counts['conversation']['summarized']} |")
        intro += ["", "会话记忆文件目前只有时间层级目录，没有非空会话摘要；对话原文仍保存在Raw中。用户长期约定字段本轮均为空。文件存在这一检查不代表所有类型的摘要都已生成。", ""]
        insert = lines.index("## 本次从最终产物重新检查的项目")
        lines[insert:insert] = intro
    names = sorted(set().union(*(details[e]["artifact_checks"] for e in engines)))
    for key in names:
        title, explanation = CHECKS.get(key, (key, "详见机器报告中的同名检查。"))
        cells = [label.get(details[e]["artifact_checks"].get(key), "未提供") for e in engines]
        lines.append(f"| {title} | {cells[0]} | {cells[1]} | {explanation} |")
    lines += ["", "## 沿用原运行报告的历史记录", "",
              "下面四项发生在运行过程中，无法只凭结束后的文件重新测量。本次保留原运行脚本的记录及原报告文件指纹，**没有把它们冒充成本次重新观测的结果**。", "",
              "| 历史检查 | Codex版原记录 | API版原记录 | 记录含义 |", "| --- | --- | --- | --- |"]
    for key, (title, explanation) in HISTORY.items():
        cells = [label.get(details[e]["historical_checks"].get(key), "未提供") for e in engines]
        lines.append(f"| {title} | {cells[0]} | {cells[1]} | {explanation} |")
    lines += ["", "旧轮次曾采用实时轮询。本次没有重跑；后续验收流程已改为结束后统一检查，因此不宣称旧轮次的执行方式符合新流程。", "",
              "## 失败与仍待完成的事项", ""]
    for engine in engines:
        failures = details[engine].get("failures", [])
        lines.append(f"- {engine}自动检查失败项：" + ("、".join(failures) if failures else "无。"))
    lines += ["- 用户侧：全部主观项目仍为待验收，未由agent代评。", "",
              "## 你接下来只需要做什么", "",
              "打开[用户评审清单及全部产物](user-review.md)，两版分别评分，一次性提交意见即可。清单已包含：", "",
              "1. 小说与自主创作质量。", "2. 跨步骤、跨轮创作连贯性。", "3. 人格与表达体验。",
              "4. 简单用户需求的实际有用性。", "5. 记忆内容的准确性与取舍。", "6. 摘要的语义质量。",
              "7. 规划和自主行为的合理性。", "8. 对话与打断恢复体验。", "9. 结构视图的易用性。", "10. 两版整体满意度。", "",
              "无需自行解读JSON或哈希；这些客观项目已由脚本检查。", "",
              "## 原始证据入口", "", "- [机器验收报告](final-artifact-acceptance.json)",
              "- [完整单元测试输出](unit-tests.txt)", "- [Codex原运行报告](codex-report.json)",
              "- [API原运行报告](api-report.json)", "- [用户评审表与所有产物链接](user-review.md)", ""]
    target = run_dir / "acceptance-report.zh-CN.md"
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=Path)
    print(render(parser.parse_args().run.resolve()))
