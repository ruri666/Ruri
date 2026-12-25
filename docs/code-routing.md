# 代码入口索引

从用户可见的入口定位最先需要读的文件。修改架构前先读 [架构约束](artificial_life_architecture.md)。

记忆文件与整理流程见 [陪伴与自主生命的长期记忆](companion-memory-plan.md)，包含存储、场景分流、旧数据迁移和验证方法。下表描述当前实现。

| 要改的行为 | 从这里读 | 就近验证 |
| --- | --- | --- |
| 自主生命额度保护 | `quota.py` 读取 Codex 账户额度，`Lifecycle.tick` 在每步前检查。5 小时或周剩余额度 ≤20% 或读取失败时进入 `quota_wait`，每分钟复查，两项均 >20% 后自动继续。手动暂停取消自动恢复。对话和记忆通道独立。 | `tests/test_lifecycle.py -k quota` |
| 连续对话与历史压缩 | [continuity.py](../src/artificial_life/continuity.py) 的 history、compact、recall，组装入口为 context.py 的 build_user。memory_review.run_reviews 在后台调用 C | 角色栏「对话上下文」显示预算、摘要来源边界、检索命中词和最近一次请求 |
| 偏好分层与来源 | 桌面采集 page_run.py → workflow.finalize → user_preferences.review_preferences。对话证据由 memory_review.review 整合，近期关注与对话核心偏好分开存放 | 在角色记忆目录中对照「用户近期关注」「用户核心偏好（对话）」和 core/user.md |
| 角色栏「打开记忆目录」 | [面板](../src/artificial_life/assets/webui.html) 搜 `btn-open-memory`、`memory-dialog` → [webui.py](../src/artificial_life/webui.py) 的 `POST /api/personas/open-memory`、`_memory_file`。只传角色 ID 列目录，加 `file` 读文件，再加 `content` 和 `revision` 保存主题或核心记忆。主题键见 `memory_review.TOPICS`，对话和生活视图见 `rollout`，实体文件见 `MEMORY_FILES`，目录取当前 `agent.memory_root`，章节格式见 [core_memory.py](../src/artificial_life/core_memory.py) | 临时角色中修改用户核心记忆，切换文件再打开核对。原始对话应只读，两个页面交替保存时旧版本应提示冲突。 |
| 在对话页选模型，开启或暂停自主生命 | `ArtificialLife.exe` → `src/artificial_life/assets/webui.html` 的 `life-controls`。 `/api/models` 读取偏好插件 `page_run.model_options` 的 Codex 模型目录，保存交给 `run_codex_native_trial.py` 的 `start_session`。开关使用 `plugin.py` 的 `lifecycle_control` | `tests/test_native_interactive_runner.py`、`tests/test_independent_channels.py` |
| 三端共享会话、人设切换与原平台回复 | `scripts/run_codex_native_trial.py:start_session` → `im_gateway.py:serve_gateway` → `im_bridge.py:enqueue/poll`；本体翻页见 `plugin.py:dialogue_history`、`webui.py`、`assets/webui.html:renderDialogue` | `tests/test_im_transport.py`、[接入说明](im_setup.md) |
| QQ 私聊、微信绑定、平台鉴权、账号匹配与语音发送 | `src/artificial_life/im_gateway.py` 的 `Gateway`、`qq_message` | `tests/test_im_transport.py` |
| 平台消息与人工生命对话的去重、排队、回执、重启恢复 | `src/artificial_life/im_bridge.py` 的 `enqueue`、`poll`、`poll_voice` | `tests/test_im_transport.py`、`tests/test_im_voice_dispatch.py` |
| `task:` 分发（`dialogue_worker.py` 逐条调用 `task_instructions`）、控制、事件和会话复用 | [任务机制](codex-tasks.md) · `src/artificial_life/codex_tasks.py` 的 `Tasks.apply/work/monitor`，同级 `../life-voice-dispatch/server.py` 的 `Dispatch.manage`、`Dispatch.work`，以及 `codex_worker.py` 的 `execute` | `tests/test_codex_tasks.py`，外挂目录 `python -m unittest -v` |
| Genie-TTS、QQ 语音与微信音频文件 | `src/artificial_life/speech.py`、`webui.py` 的 `_voice`、`im_gateway.py` 的 `enqueue_qq` 和 `send_voice`、`wechat_audio.py` | `tests/test_speech.py`、`tests/test_im_voice_dispatch.py` 和手机实际播放 |
| 模型 A 的输入、对话上下文与回复提交 | `src/artificial_life/plugin.py` 的 `dialogue_receive`、`dialogue_begin`、`dialogue_commit`，以及 `dialogue_worker.py` 的 `tick` | `tests/test_chat_status.py`、`tests/test_independent_channels.py` |
| 模型 A/C 的配置、Codex 参数、作业认领和完成字段 | [运行文档](model-routing.md)，`scripts/run_codex_native_trial.py` 的 `worker`，`src/artificial_life/native_host.py` 的 `MODEL_ROLES`、`complete` | `tests/test_native_host.py`、`tests/test_native_interactive_runner.py` |
| C 的证据、摘要、纠正、日周整理 | [memory_review.py](../src/artificial_life/memory_review.py) 的 `evidence → review`、`TASK` 和 `SCHEMA`。生命周期启动 `run_reviews`，调用原生 `memory` 通道 | `tests/test_memory_review.py` |
| 记忆分流、核心迁移、两通道读取 | `memory.py` 的 `RawDialogueStore`、`core_memory.py` 的 `migrate_persona`、`context.py` 的 `_long_term`、`plugin.py` 的 `memory_search` | `tests/test_memory_review.py`、`tests/test_independent_channels.py` |
| 无 C 宿主的记忆建议 | `dialogue_worker.py` 的 `tick`、`lifecycle.py` 的 `_save_memory_note`，仅无 C 时使用 | `tests/test_native_host.py` |
| 对话页的偏好采集入口、每来源深度、手机试读 | `webui.html` 的 `modal-preferences` 打开原有 [偏好设置页](../plugins/desktop-preferences/README.md)。 `settings_ui.py` 的 `create_settings_server` 接收当前对话服务地址，采集和记忆写入沿用 `page_run.py`、`workflow.py` | `tests/test_native_interactive_runner.py`、`plugins/desktop-preferences/tests/test_page_run.py` |
| 偏好一句话入库、原始运行记录、下一轮上下文 | `plugins/desktop-preferences/workflow.py` 的 `finalize` → `src/artificial_life/user_preferences.py` 的 `review_preferences` → `src/artificial_life/context.py` 的 `build_self`、`build_user` | `tests/test_user_preferences.py` |
| 自主活动选择、计划、定时器和边界 | `src/artificial_life/lifecycle.py`、`src/artificial_life/persistent_agent.py`，再看 [架构](artificial_life_architecture.md) 第 8–10 节 | `tests/test_independent_channels.py`、`tests/test_schedule_recovery.py` |
| Web 对话投递、待回复和流式报错 | `webui.py` 的 `_stream_message` 先接收消息再发 SSE 响应头。 `plugin.py` 的 `stream` 返回回复或待处理回执。 `assets/webui.html` 的 `refreshAll` 从 `/api/state` 恢复待回复状态 | `tests/test_chat_status.py`、`tests/test_webui.py` |
| ChatGPT 网页听写 | `plugins/chatgpt-dictation/panel.js` 负责前台录音、转写回填和自动发送，`stream.js` 将音频送入专属听写页，`bridge.js` 按面板 ID 创建并复用一个后台标签页，`dictate.js` 点击「听写」和「停止听写」并读取编辑器。面板 `assets/webui.html` 在切换人设时发出取消事件 | [安装与验收](voice_task_dispatch.md#网页听写) |
| QQ 与微信客户端转写 | `im_gateway.py` 的 `enqueue_qq` 和 `wechat_updates`，AstrBot 走 `plugins/astrbot_plugin_artificial_life/main.py` 的 `receive` | `tests/test_speech.py` |
| Web 消息已接收但迟迟无回复 | `dialogue_worker.py` 的 `tick` 把模型 A 的回复作业交给 `NativeHost`。 `scripts/run_codex_native_trial.py` 的 `worker` 在进程内认领并提交。按[排查顺序](model-routing.md#网页对话迟迟没有回复)核对队列和运行记录 | `tests/test_native_interactive_runner.py`、`tests/test_native_host.py` |
| 成果正文、下载和活动日期 | `webui.py` 的 `/api/work-preview`、`/api/work-file`，`personas.py` 的 `legacy_work` 与 `work_article`；活动开始和结束时间由 `observability.py` 输出，`webui.html` 的 `renderActivityTree` 显示 | `tests/test_chat_status.py` |

定位时先用 `rg -n 'dialogue_receive|codex_tasks|thread/start|turn/start' src ../life-voice-dispatch` 找到调用边界，再按索引下钻。HTTP 契约、开关和运维命令见 [语音任务分发](voice_task_dispatch.md)。

网页连续发送时，`assets/webui.html` 的 `streamMessage` 开启 `batch`，`plugin.py` 的 `dialogue_begin` 保存同一会话的消息 ID 并重置 3 秒空窗期。`dialogue_worker.py` 的 `tick` 到期后合并输入。分句只在 `replyElements` 渲染时进行，历史保留完整回复。回归见 `tests/test_chat_status.py`。
