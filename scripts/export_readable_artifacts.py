"""Make a human reading layer from saved metadata; never rename canonical files."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote

from artificial_life.core_memory import CoreMemoryStore, DEFAULT_CORE, DEFAULT_USER_CORE
from artificial_life.memory import RawMemory
from artificial_life.text_tree import TextTreeStore

LOCAL = timezone(timedelta(hours=8))
STATUS = {"completed": "已完成", "active": "进行中", "planned": "已计划", "interrupted": "已打断", "cancelled": "已取消", "final": "已定稿"}
SECTIONS = {"Identity": "身份定位", "Persona": "人格与表达方式", "Stable Personality": "稳定性格", "Long-term Preferences": "长期偏好",
            "Long-term Goals": "长期目标", "Important Experiences": "重要经历", "Important Relationships": "重要关系",
            "Important Facts": "重要事实", "Stable Preferences": "稳定偏好", "Communication Habits": "交流习惯", "Relationship": "与用户的关系",
            "Shared Experiences": "共同经历", "Important Agreements": "共同约定", "Stable Understanding": "稳定理解"}


def slug(text, limit):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text).strip(" .")[:limit].rstrip(" .") or "未命名活动"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {str(p.relative_to(root)): digest(p) for folder in ("memory", "works", "timeline", "plans", "state", "trees")
            for p in (root / folder).rglob("*") if p.is_file()}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def render_tree(tree, target, title):
    lines = [f"# {title}", "", "按标题和层级显示；只展示一份当前摘要（优先最终摘要，其次进行中摘要）。摘要原样摘取，未由模型重写或评分。", ""]
    if not any(n.final_summary or n.live_summary or n.summary for n in tree.nodes.values()):
        lines += ["**本轮尚无非空摘要；以下仅是已建立的层级目录。**", ""]
    def visit(parent, depth):
        for node in tree.children(parent):
            lines.extend([f"{'#' * min(depth + 2, 6)} {node.title}", "", f"状态：{STATUS.get(node.status, node.status)}", ""])
            summary = node.final_summary or node.live_summary or node.summary
            if summary:
                lines.extend(["<details>", "<summary>展开已有摘要原文</summary>", "", summary, "", "</details>", ""])
            else:
                lines.extend(["摘要：尚未生成。", ""])
            refs = node.metadata.get("summary_source_refs", [])
            lines.extend(["<details>", "<summary>查看内部编号与来源（排查时使用）</summary>", "", f"节点编号：`{node.node_id}`", "",
                          f"来源引用数量：{len(refs)}；原始记录指针：{'有' if node.raw_pointer else '无'}。", "", "</details>", ""])
            visit(node.node_id, depth + 1)
    visit(None, 0)
    write(target, "\n".join(lines))


def export(run_dir):
    output = run_dir / "中文阅读"
    guide = ["# 产物阅读入口", "", "先从这里阅读，无需识别内部编号。作品中文名取自已保存的活动标题，不重新读正文概括，也不评价内容质量。", "",
             "用户阅读目录分为两个文件夹：`中文阅读/工作产出/`和`中文阅读/记忆/`，各自按Codex版、API版区分。工作文件名包含创作/步骤名称和实际提交时间。", "",
             "作品阅读副本与原文件字节一致。原始文件、编号、时间线和引用保持不变；中文目录只是展示层。", "",
             "## 记忆先这样理解", "", "原始记录保存当时实际写入的消息、执行结果和事件；整理后的记忆从活动、时间、会话三个角度引用它们。`trees/`是这些数据的展示视图。", "",
             "| 文件 | 记载什么 | 何时需要看 |", "| --- | --- | --- |",
             "| core/self.md | agent的身份、人格、长期目标和重要约定 | 想知道它被设定成什么样的人 |",
             "| core/user.md | 用户的稳定事实、偏好及共同约定 | 查看明确保存的长期用户信息 |",
             "| trees/activity.md | 按任务及子任务组织的状态、摘要、执行片段和来源 | 查看做过什么、每个任务留下了什么记忆 |",
             "| trees/temporal.md | 按年/月/周/日组织的经历摘要与来源 | 回顾某一段时间发生了什么 |",
             "| trees/conversation.md | 按时间和对话片段组织的会话摘要与来源 | 回顾聊过什么；本轮还没有生成会话摘要 |",
             "| user_raw_dialogue.jsonl | 用户输入原文及时间、会话编号 | 需要核对用户究竟说了什么时 |",
             "| agent_raw_dialogue.jsonl | agent回复、执行结果及大量程序事件 | 排查细节；文件名虽有dialogue，内容并非只有聊天 |",
             "| metadata/cursors.json | 原始记录已经处理到哪个编号 | 程序断点，不是人的记忆内容 |", "",
             "## 哪些不是额外的新记忆", "",
             "- `trees/memory_activity_tree.md`和`trees/memory_temporal_tree.md`是对应记忆的展示版本，内容重复是正常的。",
             "- 同一节点里的Summary、Live Summary、Final Summary分别是通用、进行中、最终摘要字段，可能含相同文本，不代表三段不同经历。中文阅读版只选一份展示。",
             "- 活动树展示任务关系和执行状态；日程树展示安排。计划本身不等于已发生的经历。",
             "- Timeline是带序号和校验的事实日志；state、contexts、timers主要服务运行和恢复，不必作为日常阅读入口。", ""]
    manifest = {"model_calls": 0, "canonical_files_unchanged": True, "engines": {}}
    for engine, display in (("codex", "Codex版"), ("api", "API版")):
        root = run_dir / engine
        work_dest, memory_dest = output / "工作产出" / display, output / "记忆" / display
        before = snapshot(root)
        trees = {kind: TextTreeStore(root / f"memory/trees/{kind}.md", kind, kind).load() for kind in ("activity", "temporal", "conversation")}
        facts = sorted((json.loads(line) for p in (root / "timeline").rglob("*.jsonl")
                        for line in p.read_text(encoding="utf-8").splitlines() if line), key=lambda e: e["seq"])
        artifacts = [e for e in facts if e["event_type"] == "lifecycle.artifact_committed"]
        entries = []
        for ordinal, event in enumerate(artifacts, 1):
            item = event["payload"]
            source = Path(item["path"]).resolve()
            assert source.is_relative_to(root.resolve()) and digest(source) == item["sha256"]
            node = trees["activity"].nodes[item["activity_id"]]
            parent = trees["activity"].nodes.get(node.parent_id)
            cycle = parent.title if parent else node.title
            moment = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00")).astimezone(LOCAL)
            filename = f"{ordinal:02d}-{slug(cycle, 18)}-{slug(node.title, 28)}-{moment:%Y%m%d-%H%M%S}.md"
            target = work_dest / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and digest(target) != item["sha256"]:
                raise ValueError(f"阅读副本已被修改，保留用户修改：{target}")
            if not target.exists():
                target.write_bytes(source.read_bytes())
            assert digest(target) == item["sha256"]
            at = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00")).astimezone(LOCAL).strftime("%H:%M:%S")
            entries.append(dict(time=at, cycle=cycle, step=node.title, readable=str(target.relative_to(run_dir)),
                                source=str(source.relative_to(run_dir)), sha256=item["sha256"]))
        for kind, title in (("activity", "按活动查看记忆"), ("temporal", "按时间查看记忆"), ("conversation", "按会话查看记忆")):
            render_tree(trees[kind], memory_dest / f"{title}.md", title)
        raw = RawMemory(root / "memory")
        records = {stream: [r.to_dict() for r in raw.store(stream).records()] for stream in ("user", "agent")}
        dialogue = sorted([r for values in records.values() for r in values if r["kind"] == "dialogue"],
                          key=lambda r: (r["recorded_at"], 0 if r["role"] == "user" else 1, r["record_id"]))
        lines = ["# 对话记录（只保留聊天消息）", "", "从Raw逐条原样摘录，过滤程序事件和执行结果，没有新增概括。", ""]
        for record in dialogue:
            at = datetime.fromisoformat(record["recorded_at"].replace("Z", "+00:00")).astimezone(LOCAL).strftime("%H:%M:%S")
            lines.extend([f"## {at} · {'用户' if record['role'] == 'user' else 'Agent'}", "", record["text"], ""])
        write(memory_dest / "对话记录.md", "\n".join(lines))
        filled = {}
        for file, defaults, title in (("core/self.md", DEFAULT_CORE, "角色长期设定"), ("core/user.md", DEFAULT_USER_CORE, "用户长期约定")):
            values = CoreMemoryStore(root / "memory" / file, title=title, defaults=defaults).read()
            filled[file] = [key for key, value in values.items() if value.strip()]
            lines = [f"# {title}", "", "只展示已填写字段，内容原样摘录。", ""]
            for key in filled[file]:
                lines.extend([f"## {SECTIONS.get(key, key)}", "", values[key], ""])
            if not filled[file]:
                lines.append("本轮所有字段均为空。用户消息仍在原始记录中，不能将其当作已归纳的长期用户记忆。")
            write(memory_dest / f"{title}.md", "\n".join(lines))
        counts = {kind: dict(nodes=len(tree.nodes), summarized=sum(bool(n.summary or n.live_summary or n.final_summary) for n in tree.nodes.values())) for kind, tree in trees.items()}
        manifest["engines"][engine] = dict(artifacts=entries, memory_counts=counts, filled_core_fields=filled,
                                           raw_record_kinds={key: dict(Counter(r["kind"] for r in values)) for key, values in records.items()})
        guide += [f"## {display}", "", f"已提交作品：{len(entries)}份。以下按实际提交顺序排列，标题来自对应活动和步骤。", "",
                  "| 时间 | 所属创作/任务 | 本步骤做什么 | 阅读作品 |", "| --- | --- | --- | --- |"]
        for i, entry in enumerate(entries, 1):
            path = Path(entry["readable"]).as_posix()
            guide.append(f"| {entry['time']} | {entry['cycle'].replace('|', '／')} | {entry['step'].replace('|', '／')} | [第{i:02d}份]({quote(path, safe='/')}) |")
        guide += ["", "### 记忆阅读入口", "", "| 视角 | 本轮情况 | 入口 |", "| --- | --- | --- |"]
        for kind, title in (("activity", "按活动查看记忆"), ("temporal", "按时间查看记忆"), ("conversation", "按会话查看记忆")):
            value = counts[kind]
            path = (memory_dest / f"{title}.md").relative_to(run_dir).as_posix()
            guide.append(f"| {title} | {value['nodes']}个节点，其中{value['summarized']}个有摘要 | [打开]({quote(path, safe='/')}) |")
        for title in ("角色长期设定", "用户长期约定", "对话记录"):
            path = (memory_dest / f"{title}.md").relative_to(run_dir).as_posix()
            guide.append(f"| {title} | {'尚无已填写字段' if title == '用户长期约定' and not filled['core/user.md'] else '原样展示已保存内容'} | [打开]({quote(path, safe='/')}) |")
        guide += ["", f"原始记录有用户消息{len(records['user'])}条；agent侧记录{len(records['agent'])}条，其中包含大量程序执行事件。日常查看对话请用上面的“对话记录”。", ""]
        assert before == snapshot(root), "Canonical artifacts were changed during export"
    guide += ["## 评审与追溯", "", "- [一次性用户评分表](user-review.md)", "- [中文版自动验收报告](acceptance-report.zh-CN.md)",
              "- 内部编号和原文件映射保存在`readable-manifest.json`，仅用于排查和核对。", ""]
    # Preserve annotations in the previous presentation layout, outside the two
    # new reading folders. Never move any canonical engine memory/work root.
    for display in ("Codex版", "API版"):
        previous = (output / display).resolve()
        if previous.exists():
            archive = (run_dir / "旧版阅读备份" / display).resolve()
            index = 2
            while archive.exists():
                archive = (run_dir / "旧版阅读备份" / f"{display}-{index}").resolve()
                index += 1
            assert previous.is_relative_to(output.resolve()) and archive.is_relative_to(run_dir.resolve())
            archive.parent.mkdir(parents=True, exist_ok=True)
            previous.rename(archive)
    write(run_dir / "阅读入口.md", "\n".join(guide))
    write(run_dir / "readable-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    review = run_dir / "user-review.md"
    if review.exists() and "阅读入口.md" not in review.read_text(encoding="utf-8"):
        with review.open("a", encoding="utf-8") as f:
            f.write("\n\n建议从[中文命名作品及记忆阅读入口](阅读入口.md)开始，原有评分内容保持不变。\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=Path)
    result = export(parser.parse_args().run.resolve())
    print(json.dumps({"canonical_files_unchanged": result["canonical_files_unchanged"],
                      "readable_artifacts": {key: len(value["artifacts"]) for key, value in result["engines"].items()}}, ensure_ascii=False))
