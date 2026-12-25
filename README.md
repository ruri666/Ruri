# Artificial Life · 持续生命周期（0.4.0）

在 Windows 双击项目里的 [ArtificialLife.exe](ArtificialLife.exe)，浏览器直接打开对话页。在同一页设置 A（对话和决策）与 C（记忆），实际工作交给 Codex App Server，点击 **开启自主生命** 或 **暂停自主生命**。首次安装和退出方式见 [运行文档](docs/model-routing.md)。

点击 **打开记忆目录**，在面板中查看和编辑 **关于自己、关于用户、关于我们**。每条用 `## 标题` 开头，下一行写正文。**查看来源** 可核对原始编号。**对话原文** 连续展示双方发言，**自主生活** 记录各次活动与结果。旧核心文件在首次迁移时归档，历史记录分批整理。详见[长期记忆](docs/companion-memory-plan.md)。

插件主体是可移植记忆与自主生命周期管理；宿主保留原有模型、工具、权限和执行环境。
新增 `--engine native`（8771）将到期活动交回原 agent 执行，不启动受限子模型。
无人值守运行仍需宿主提供独立唤醒入口；CLI/API/DSH 版保留为可选独立适配器。
详见 [原生宿主插件说明](plugins/artificial-life/README.md)。

2026-11-02：原强制验收、事前冻结、证据归档和用户评分清单流程已取消。下方链接的旧验收
文档及脚本仅保留作历史参考，不再作为开发前置条件或自动执行流程。

按用户最新要求，两种探索模式均保持自主活动，不再提供全局“等待新命令”。模型可以
选择具体工作、探索或娱乐。需要恢复精力时，选择与用户兴趣相关的娱乐。连续空结果触发
重新规划。历史等待会迁移为待选择状态，显式暂停保持暂停。见[持续活动合同与验收](docs/always_engaged_acceptance.md)。

空元数据记录保留在历史中，不显示成“给你的成果”；规划阶段支持按需记忆/工具查询。
[早期留白循环诊断](docs/quiet_wait_acceptance.md)中的全局等待策略已被上述持续活动要求取代。

新增可切换的探索动机：**从自己的兴趣出发** / **为你探索与分担**。后者依据已提交的
用户交流和记忆，由模型自主选择可帮助的工作或效率工具；成果进入当前会话的“给你的成果”
列表，也成为后续聊天的共同背景。人设与执行节奏保持独立。共享工具调用示例：
`exploration_mode(mode="user_service", conversation_id="default")`；切回使用 `mode="persona"`。
配置持久保存在该人设工作区的 `config/exploration.json`。切换不启动或恢复已停止实例。
详见[模式说明、客观验收与用户评分表](docs/user_service_acceptance.md)。

执行中的活动现在可以根据真实工具结果继续选择工具、修改参数、检索记忆，并把实测成功的
参数化工具组合保存为新能力。对话使用独立的人设表达合同，并可按当前会话再次查询记忆。
能力扩展限于当前工作区已注册执行器的组合，尚未自动接通外层宿主所有插件或安装新软件。
客观验收及完整用户评分表见 [体验合同](docs/experience_contract.md)。

本项目的核心是四个对用户可见的概念：**记忆树（活动层次和时间层次）、活动树、日程树、Heartbeat**。Agent 由常驻服务拥有生命周期，不由某个聊天或可视化界面拥有。人设由用户通过统一工作区入口指定，每个人设拥有独立的记忆、活动、日程和产出；旧根 `D:/memory` 保留原有数据。连续工作模式与可选自主活动提案见 [配置与验收](docs/autonomy_modes_acceptance.md)。

现有三个执行版本：**Codex 版**（8768，D:/memory）、**模型 API 独立版**（8769，D:/memory/standalone）及 **DeepSeek Harness 版**（8770，D:/memory/dsh）。三版共用核心机制、插件活动与界面，只替换 Host。[API 独立版说明](docs/standalone.md)；[DeepSeek Harness 配置与验收](docs/deepseek_harness.md)。

## 当前运行方式

```text
Windows 登录启动任务 → supervisor → 常驻生命周期服务
                                      ├─ Heartbeat（默认30分钟）
                                      ├─ Lifecycle → Host接口 → Codex CLI / DeepSeek Harness / 直接模型API
                                      ├─ 文件记忆 / 活动树 / 日程树
                                      └─ HTTP工具服务 ← Web UI / MCP代理 / 其他客户端
```

- 无用户输入时，自主规划下一轮活动及父子日程；到执行窗口后调用所选执行环境完成一步实际工作、写入成果与 Raw、更新摘要，再等待下一次唤醒。
- 一个活动树完成后继续规划下一轮，不因某次回复完成而退出。
- 用户对话与自主生命周期各有独立执行通道，互不抢占；共享已提交信息。用户需求进入后续自主规划上下文，由模型决定如何采纳，日程与调度心跳推进已提交计划。见[独立通道说明](docs/independent_channels.md)。
- 模型调用不持有核心写锁，界面查询、Heartbeat 与用户输入保持可用。
- 故障保存错误并退避重试，失败不伪造完成；进程异常由 supervisor 重启。Windows 任务负责当前用户登录启动。
- `Host` 是执行接口，现有 Codex CLI、DeepSeek Harness headless 和直接 Chat Completions API 三个适配器，四类核心机制保持一致。

当前实现的工作执行以创作/整理文档为主：执行适配器返回完整成果正文，服务负责落盘和事实提交。它不是无限制 shell 执行器，也没有宣称能独立完成和验收任意软件、外部操作任务。Codex CLI 使用已登录账户、临时 exec 和结构化输出，不嵌套调用 DeepSeek；API 版直接使用所配模型。维护摘要采用带来源的确定性摘录，不额外调用模型做语义压缩。提示、执行日志、结果均在各 root/runtime/executions。

## 四个可见结构

打开 [当前本机界面](http://127.0.0.1:8768/)，对话下方可展开四个面板。也可直接打开以下文件：

| 概念 | 可读视图 | 数据来源 |
| --- | --- | --- |
| 记忆树 · 活动层次 | trees/memory_activity_tree.md | memory/activity_memory.md 的摘要、Raw pointer 与来源引用 |
| 记忆树 · 时间层次 | trees/memory_temporal_tree.md | memory/temporal_memory.md 的年/月/周/日结构 |
| 活动树 | trees/activity_tree.md | Activity/Execution Segment 的父子、状态、实际起止时间 |
| 日程树 | trees/schedule_tree.md | plans/schedule.json 的日期→父工作窗口→子窗口，含活动关联 |
| Heartbeat | trees/heartbeat.md | timers/timers.json、真实心跳事件、运行状态和下次唤醒时间 |

`trees/overview.json` 是统一机器视图，`plans/schedule_tree.json` 是计划的树形投影。它们可重新生成，不是另一套事实源；计划仍不同于执行事实。父子日程必须引用有效父节点、无环且子窗口在父窗口内。

HTTP GET `/api/structures` 和 MCP/HTTP 工具 `structure_get` 使用同一个核心接口，界面不会另造树。Heartbeat 面板显示运行中/规划中/执行中/回复中/等待/重试、上次心跳、下次心跳、下一自主工作和错误。

Web 对话支持 [中文听写和回复朗读](docs/model-routing.md#网页语音对话)。QQ／微信由项目自己的 [消息接入服务](docs/im_setup.md) 接入现有对话通道与宿主模型。

## 启动、停止与客户端

需要 Python 3.12+；Codex 版另需已登录的 Codex CLI。API 版只需模型 API 和本体包，无 MCP 运行依赖。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[mcp,test]"
# 前台调试，Ctrl+C 会停止该调试进程：
.\.venv\Scripts\python.exe -m artificial_life.daemon --root D:/memory --port 8768
# 当前用户登录自启动、异常恢复、独立于聊天：
.\scripts\install_lifecycle.ps1
# API 独立版：先按 docs/standalone.md 配好环境变量与 config/api.json：
.\.venv\Scripts\python.exe -m artificial_life.daemon --engine api
# 或独立登录任务：
.\scripts\install_lifecycle.ps1 -Engine api
```

本机任务名 `ArtificialLife-LinDeng`。常驻服务持有唯一 root lease，客户端不能再用 --root 并发打开 D:/memory。

```powershell
# MCP 客户端只连接常驻服务，客户端退出不停止 agent：
.\.venv\Scripts\python.exe -m artificial_life.mcp_server --connect http://127.0.0.1:8768
# 显式停止并禁用登录启动（记忆不删除）：
.\scripts\stop_lifecycle.ps1
```

`lifecycle_control(action=pause/resume)` 控制自主通道，`dialogue_control(action=pause/resume)` 单独控制对话通道。两者有独立状态、取消信号及线程，暂停其中一方不暂停另一方。独立服务的生命延续依赖机器运行和账户/网络可用；登录任务不意味着断电时执行。

ChatGPT 网页听写、QQ 和微信客户端转写与 Genie-TTS 回复见 [语音链路与 Codex 任务分发](docs/voice_task_dispatch.md)。查找实现入口和对应测试见 [代码入口索引](docs/code-routing.md)。

`--root` 或 `--standalone` 是旧的工具型 MCP 调试模式，没有自主执行 host，其寿命随客户端变化；不应与常驻生命周期模式混淆。可视化旧启动器 `artificial_life.webui --harness` 也只是调试入口。

插件模板连接常驻服务。`scripts/package_plugins.py` 可生成本机 Codex/Claude Code 包和 dsh Cordis bundle，DSH模板默认连接8770。已有全局注册不会自动修改；旧缓存指向8767不代表已经升级。DSH持续执行适配器已实现；Claude Code 本机未安装。

## 验证与真实运行证据

两版共用的固定90分钟场景、在线复现命令和严格判定条件见 [固定验收](docs/acceptance.md)。离线固定时钟回归和真实模型90分钟运行分别判定。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q src tests scripts
.\.venv\Scripts\python.exe -m pip wheel . --no-deps -w var/wheels
```

离线测试显式使用 MockLLMProvider / MockHost，不会消费真实模型。新增覆盖：无用户自主规划与跨轮活动、实际文件落盘、用户打断后恢复同一活动、暂停仍能回答、重启保留到期时间、失败不伪造完成、未来日程不提前执行、树投影不改 Raw、父子日程校验。

本机真实 Codex 已无用户输入完成一轮规划和第一项续篇，文件在 D:/memory/works/autonomous/。真实浏览器已确认四面板、树节点和目录，浏览器输入后收到后台 Codex 的林灯回复；验收对话独立标识为 runtime-verification。Windows 登录任务已注册并运行；已验证 supervisor 异常重启后的状态与原始历史前缀保留。具体结果见 D:/memory/runtime/ 的报告和日志。

API 版已通过真实 DeepSeek 自主规划和首步创作、浏览器输入与回复，并通过单独 HTTP 夹具覆盖不启动任何 agent 进程、跨步完成、重启恢复、故障和取消。当前完整测试统计与两版90分钟产物验收见 [固定验收](docs/acceptance.md)，早期在线证据见 D:/memory/standalone/runtime/api-verification.json。登录任务与 supervisor 同样复用；API 模型、地址和密钥环境变量名均可配置，未保存密钥到记忆或日志。

## 仍未完成的保证

- 任意多文件崩溃点 exactly-once、Activity 树完全从 Timeline 重建、逐条摘要真实性/来源 hash 校验。
- 多用户隐私边界、认证/TLS、真正多队列 inbox；目前串行处理一个 pending turn。
- 其他尚未接入的执行环境（如 Claude Code）的真实自主 adapter。
- 无限历史的上下文预算、长期性能/成本评估；Temporal 事实分桶仍以 UTC 为准，日程视图采用 Asia/Shanghai。
- OS 任务在下次真实登录时的整体验收尚需实际登录事件；若移动虚拟环境或 Codex executable，需更新任务。

所有 Raw/Timeline 只追加。D:/memory/session.json 是早期“仅本会话”的历史配置，已由用户新要求及 config/lifecycle.json、核心约定中的独立生命周期规则取代；不应再限制 agent。

接入与设计：[plugin_integration.md](docs/plugin_integration.md)、[architecture](docs/artificial_life_architecture.md)。Codex适配依据[官方非交互执行文档](https://learn.chatgpt.com/docs/non-interactive-mode)。
