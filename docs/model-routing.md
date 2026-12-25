# A、C 与 Codex 对话、自主执行与记忆整理

Codex 原生面板按作业类型选模型。入队时固定本次使用的模型和推理强度。

| 作业 | 模型 | 何时运行 | 输出 |
| --- | --- | --- | --- |
| `reply` | A | 对话通道处理已接收消息 | 回复正文 |
| `plan`、`route` | A | 自主通道到达决策边界 | 选择已有活动或生成活动树与计划 |
| `work` | Codex App Server | 已提交日程到期 | 执行结果、证据和作品 |
| `memory` | C | 每分钟检查新增记录，合并到期的日、周整理 | 有来源的活动摘要和长期记忆变更，可为空 |

## 场景与模型独立

`inference.runtime_scene` 按作业和入口选择能力，不按模型名判断。普通对话用 `chat`，开启联网的 Codex 对话用 `chat_web`。任务指令和回执用 `dispatch`，记忆整理和压缩用 `memory`，规划与路由用 `decision`。只有 `chat_web` 打开网页搜索。API 适配器目前仅提供文本推理。

执行场景 `execution` 走独立的 Codex App Server，用户任务同样交由外部分发服务执行。执行模型沿用该服务的 Codex 配置，不继承 A、C 的模型或精简参数。CLI 推理按作业从本机模型目录复制匹配项并统一覆盖工具字段，不改原缓存。缓存缺失或没有匹配项时保留命令行精简参数，实际工具开销可能增加。

网页、QQ、微信共用对话服务。对话提交后，C 从绑定会话读取双向交流，按来源整合记忆。下一次规划或对话读取已落盘的结果。日程只在自主通道提交，确定性心跳决定执行时机。暂停自主生命后，对话和记忆整理仍可运行。退出面板服务时三条通道一起停止。

旧配置自动为 C 选用 `gpt-6.2-sol` 和 `medium`，保存后写入配置文件。无 C 的宿主仍可使用 A 的偏好与经验提议。接入 C 的原生面板由 C 统一整理，桌面偏好采集继续使用原有写入入口。文件、来源校验与迁移见[长期记忆](companion-memory-plan.md)。

## 每次怎么启动

1. 在 Windows 双击项目根目录的 [ArtificialLife.exe](../ArtificialLife.exe)。浏览器直接打开 [本机对话页](http://127.0.0.1:8771/)。
2. 展开 **模型设置**，选择 A 和 C 并分别设置推理强度，再保存。选项读取本机 Codex 的模型目录，与偏好采集页共用。保存后可聊天，新建的作业使用保存后的配置。配置保存在启动根目录的 `config/codex-models.json`，重开时自动载入。
3. 同一页点击 **开启自主生命** 或 **暂停自主生命**。每次打开 EXE 时自主通道处于暂停状态。暂停会取消正在执行的自主作业，对话可继续；再次开启后由调度器继续。已提交的记忆与活动保存在人设工作区。
4. 要退出本次运行，在 EXE 打开的窗口按 `Ctrl+C`。

首次使用需要在当前项目运行 `python -m venv .venv` 与 `.\.venv\Scripts\python.exe -m pip install -e ".[mcp]"`，并登录 Codex CLI。默认打开 `~/.artificial-life/native` 中当前选中的人设。开发时可在运行器中用 `--panel --root ... --persona-id ...` 指定其他工作区。

点 **用户偏好采集** 可在对话页内打开原有设置页，选好来源后由你发起采集。写入仍走当前人设的记忆服务。成果预览会从旧核验回执定位同人设、校验值一致的原文件，预览历史写作包的正文，下载保留完整原文件。活动树显示开始与结束的年月日和时刻。

## 命令行调试

EXE 调用项目里的 Python 环境和运行器，请把它保留在项目根目录。维护者可以在项目根目录重新编译它。

```powershell
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /optimize+ /out:ArtificialLife.exe .\scripts\StartLife.cs
```

```powershell
.\.venv\Scripts\python.exe scripts/run_codex_native_trial.py --output ./var/trial-ac --model-a "你的A模型ID" --model-c gpt-6.2-sol --effort-c medium --duration 0
```

`--output` 可省略，运行记录会写到 `var/life-*`。自行传入时请用新目录。启动默认从 `default` 对话取用户相关信息，可用 `--conversation-id` 指定人设所属的其他会话，或用 `--persona-directed` 使用以人设自身兴趣为主的模式。命令行可用 `--effort-a` 和 `--effort-c` 指定推理强度。模型可用性由当前 Codex 模型提供方决定。

模型配置见 `/api/health` 的 `lifecycle.execution.models`。A 和 C 使用只读 CLI 和结构化输出。实际工作经 [Codex 任务服务](codex-tasks.md) 的持久会话执行。面板退出会暂停自主活动，独立任务服务中的用户委托继续执行，重开面板后恢复跟踪。

## 网页语音对话

安装 [ChatGPT 听写扩展](voice_task_dispatch.md#网页听写) 后，点击 **开始听写**，看到 **请说话** 后说话，点击 **说完了** 即转写并自动发送给当前人设。点击回复旁的 **朗读** 使用 Genie-TTS，自动朗读选项随浏览器保存。

## 网页对话迟迟没有回复

1. 查看 `/api/state` 的 `pending_turns`，确认消息已提交。等模型时网页显示待回复，刷新后从同一状态恢复。流式请求等待最多 30 秒，之后页面继续查询后台状态。
2. 在 `/api/health` 查看 `lifecycle.dialogue` 与 `lifecycle.execution`。已入队的模型 A 作业写在当前人设的 `runtime/host-jobs/`。看对应 `state.json` 是 `queued` 还是 `claimed`。
3. 作业认领后，项目 `var/life-*/jobs/<job_id>/` 会记录 `command.json`、`stderr.log` 和 `final-state.json`。队列持续为 `queued` 且没有运行记录时，从启动窗口查看执行线程报错。Web SSE 拒绝发送时读取 HTTP 返回的 JSON 错误。

## 参考实现

- [OpenAI Agents SDK 的结构化代理示例](https://github.com/openai/openai-agents-python/blob/main/examples/agent_patterns/agents_as_tools_structured.py) 将面向用户的代理与具体任务能力分开。本项目沿用这个责任划分，通过现有持久队列交接。
- [Anthropic 的模型路由与编排指南](https://www.anthropic.com/research/building-effective-agents) 支持按职责选不同规模的模型，用既有程序约束控制流程。
- [Codex 原生交互协议](https://github.com/openai/codex/blob/main/codex-rs/docs/protocol_v1.md) 将界面中断交给执行层。本项目的按钮沿用 `lifecycle_control`，运行器按现有作业的取消状态结束对应 Codex 子进程。
- [Anthropic Managed Agents 的工程实践](https://www.anthropic.com/research/managed-agents) 将会话历史与执行环境分离。本项目沿用独立的对话通道和自主作业队列。
- [DeepSeek Harness 执行原型](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/main/docs/003-execution.md) 用于对照具体执行任务与进度回执边界。

## 精简推理与外部 API

主面板的 A 负责日常对话和决策，C 负责长期记忆和压缩。两者可分别选提供商。旧配置自动沿用 Codex 登录，推理在独立空目录中运行，跳过用户配置，关闭 shell、应用、插件与记忆注入。只有 A 的对话可勾选联网搜索，搜索词和用量显示在「对话上下文」。Codex 任务执行器单独运行。

API 提供商接收所选角色的完整请求，包括相关对话和记忆。模型 ID 由用户填写。启动面板之前在本机进程环境配置密钥，切换提供商后不自动向其他服务重试。

| 提供商 | 环境变量 |
| --- | --- |
| OpenAI | OPENAI_API_KEY |
| DeepSeek | DEEPSEEK_API_KEY |
| Gemini 的 OpenAI 兼容端点 | GEMINI_API_KEY |
| 自定义 A / C | COMPANION_A_BASE_URL 和 COMPANION_A_API_KEY，C 对应改为 COMPANION_C |

自定义地址填写 API 根路径，例如 http://127.0.0.1:8000/v1。仅回环地址允许使用 HTTP 或省略密钥。服务需支持 /chat/completions、JSON 对象输出。适配器按本地结构校验回复。API 模式未接入联网工具。桌面偏好整理模型填 follow-C 才会跟随外部 C，手动和定时采集都受影响。
