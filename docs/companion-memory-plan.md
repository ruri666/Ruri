# 陪伴与自主生命的长期记忆

Windows 原生面板使用[模型 A、C 和 Codex](model-routing.md)。A 对话与决策，Codex 执行活动，C 整理已提交的事实。三者按角色工作区隔离。默认目录为 `%USERPROFILE%/.artificial-life/native/personas/<id>/`。

## 面板与文件

打开 **记忆目录**，选择下列主题或记录。主题用 Markdown 编辑，每条以 `## 标题` 起头，下方填写正文。查看来源可核对原始编号。手动修改的条目标为 `manual:<时间>`，模型不能覆盖同名条目。删除条目保留原始事实和处理进度。

| 入口 | 存储位置 | 读写规则 |
| --- | --- | --- |
| 修改人设 | `persona.json` | 用户指定，加载上下文时注入一次 |
| 关于自己、关于用户、关于我们、用户核心偏好、用户近期关注 | `memory/long_term/<conversation_id>.json` | 对应 self、user、together、stable、recent。共用一个文件，五类结论、来源和处理游标同时提交 |
| 角色核心记忆、用户核心记忆 | `memory/core/self.md`、`memory/core/user.md` | 手工资料和桌面偏好插件的既有入口。编辑时保留原有章节名 |
| 对话原文 | `memory/raw/dialogue.jsonl` | 用户和角色的原话，按会话标识和时间显示，含未回复消息 |
| 自主生活 | `memory/raw/life.jsonl` | 活动、执行区间、实际结果与受阻记录。面板隐藏技术字段，调度事实留在 Timeline |
| 活动、时间、对话记忆树 | `memory/trees/{activity,temporal,conversation}.md` | 只读。活动树保留父子节点和执行区间，时间树按日期组织，原始编号可回查 |

首次打开角色时，旧文件按目录移动。目标已存在时停止迁移，避免覆盖。原始记录保留原编号和原文。偏好导入证据位于 `raw/preference_imports/`。处理进度位于 `metadata/cursors.json`，会话摘要位于 `metadata/continuity-<会话哈希>.json`。

新建角色时可以复制来源角色的整个 memory 目录。角色的人设、时间线、计划和作品留在原工作区。

## 一次整理

1. 生命周期启动独立的记忆线程。每 60 秒检查绑定会话的已提交回复、关联用户原话和活动结果。暂停自主生命时对话和整理仍独立运行。每批至多 32 条，启动时从上次游标继续。心跳和普通状态变化不会触发模型。
2. `memory_review.evidence` 取每条用户原话前 2000 字、回复前 800 字、活动结果前 900 字。C 读取这些摘录、当前人设、手工资料和旧结论。模型执行期间释放角色锁。跨日、跨周且有待整理内容时，同一次请求加入 daily、weekly。
3. C 分别返回活动摘要与长期记忆变更。普通进展只更新节点。新结论必须引用本批次或已有记忆中的来源。相同主题和标题合并，空正文移除过时结论。允许零变更。角色或资料已变化时舍弃过期结果。
4. `context.py` 为对话和自主决策分别读取对应会话和绑定会话的三类记忆，每类取最近更新的 12 条。其余条目通过 `memory_search` 的 mixed 查询按标题或正文检索。原文来源形如 `raw:user:ur_000000000001`，可在对话原文或自主生活中查找末尾编号。

例如角色写完第二版副歌时，活动节点记下进展。只有实际分享后，“关于我们”才有依据记下用户听过第二版。用户当天想安静休息也无需变成长期偏好。

## 旧数据与验证

人设工作区首次加载旧核心文件时，原样归档到 `memory/metadata/core_before_migration.md`，移出匹配当前人设的副本、重复章节和旧路由写入的时间线笔记。原有 `user_raw_dialogue.jsonl` 和 `agent_raw_dialogue.jsonl` 原样移到 `memory/raw/`，和新文件一起按原编号读取。历史资料随 C 的新批次逐步整理。没有 persona.json 的旧独立工作区仍按用户和角色分流，存放在 `raw/`。

检查 `/api/health` 的 `lifecycle.execution.models.C`，再查运行目录 `jobs/<id>/command.json` 的 role、模型和强度。作业完成后核对长期文件的 `reviewed_at`、`cursor` 与条目来源。活动摘要看面板活动树。代码和测试见[代码入口索引](code-routing.md)。
