# 本地语音对话与 Codex 任务分发

## 网页听写

1. 在已登录 ChatGPT 的 Edge 配置中打开 `edge://extensions/`，开启开发人员模式，点击“加载解压缩的扩展”，选择仓库的 [plugins/chatgpt-dictation](../plugins/chatgpt-dictation) 目录。
2. 升级时在扩展页重新加载，确认版本为 1.3.2，关闭旧听写页，刷新 [本机面板](http://127.0.0.1:8771/)。首次点击 **开始听写** 时允许本机面板使用麦克风。
3. 点击 **开始听写**。扩展点击后台 ChatGPT 的 **听写**，等音频流和 **停止听写** 按钮都就绪，面板显示 **请说话**。说完点击 **说完了**。扩展点击后台 **停止听写**，等文字连续 1 秒不再变化，将返回文字插入面板输入框光标处，自动发送给当前人设。已有输入框文字会一起发送。
4. 录音中点面板 **发送** 或按 Enter 与 **说完了** 等效。切换人设取消听写。测试时确认每轮只发送一次，未识别到文字时不提交。用“你好吗？”检查句尾和标点完整，提交后输入框应为空，回复期间新写的草稿应保留。
5. 面板初始化时创建一个后台临时页。连续听写复用该页。取消、超时或刷新面板时在原标签页重新加载，标签页 ID 保持不变。手动关闭后台页后需要刷新面板。
6. 点击 **说完了** 后，扩展点击 ChatGPT 的 **停止听写**。**取消听写** 会放弃当前录音，**发送** 会把内容发给 ChatGPT，均不可用来结束录音。
7. 启动超过 15 秒或转写超过 30 秒会停止并提示原因。启动和转写期间禁止重复提交。若仍一直显示开启麦克风，检查扩展版本并刷新面板。

面板采集 24 kHz 单声道音频，经扩展转给配对的 ChatGPT 临时页。该页的 [stream.js](../plugins/chatgpt-dictation/stream.js) 将音频交给网页听写，ChatGPT 处理录音，项目服务只接收最终发送的文字。扩展会话存储只保存标签页 ID。网页更新后检查 [dictate.js](../plugins/chatgpt-dictation/dictate.js) 的按钮和编辑器选择器。

## 语音路由

| 入口 | 转写 | 朗读 |
| --- | --- | --- |
| 本地网页 | Edge 扩展调用 ChatGPT 网页听写 | Genie-TTS 按句合成和播放，可停止或开启自动朗读 |
| QQ | QQ 客户端转写 | Genie-TTS 合成后通过 OneBot 发送 |
| 微信 | 微信客户端转写 | Genie-TTS 合成后通过 iLink 发送 |

## 调用流

网页、QQ、微信共用模型 A 的对话入口。直接描述委托即可。A 读取本会话有权查看的任务，区分查询、创建和控制。详见[任务管理与验收](codex-tasks.md)。网关只做消息去重和回传，不再提前创建会话。

## 已有成果与采用方式

| 来源 | 复用方式 |
| --- | --- |
| DeepSeek Harness Super-agent 原型 | 采用持久任务、原入口与执行会话分离、回执去重和明确的执行状态。原型是 GitHub 仓库管理 harness，本项目直接使用已有人工生命和 Codex。 [原型仓库](https://github.com/deepseek-ai/dsh-superagent-prototype) · [任务执行](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/main/docs/003-execution.md) · [开发者代码地图](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/main/docs/007-architecture.md) |
| Anthropic Research | 采用工作会话的独立上下文。模型 A 将依赖步骤整组交给一个工作会话。 [Orchestrator–worker 架构](https://www.anthropic.com/research/multi-agent-research-system) |
| OpenAI Codex App Server | 直接调用稳定 `thread/start`、`turn/start` 和 `turn/completed`。工作模型保留原生工作区搜索、工具和持久聊天记录。 [App Server 协议](https://learn.chatgpt.com/docs/app-server) · [桌面会话链接](https://learn.chatgpt.com/docs/reference/commands#deep-links) |
| 社区 Codex 微信桥、腾讯 iLink 和 NapCat | 对照社区的 App Server 与消息桥实现，保留本项目已绑定账号的 IM 网关。QQ 语音复用 OneBot `record` 消息段。 [社区微信桥](https://github.com/renqingfei/codex-wechat-channel) · [腾讯 iLink 插件](https://github.com/Tencent/openclaw-weixin) · [NapCat 消息实现](https://github.com/NapNeko/NapCatQQ/blob/main/packages/napcat-onebot/api/msg.ts) |
| Genie-TTS | 复用本机的 GPT-SoVITS ONNX 权重和已有 `/v1/audio/speech` 服务。语音保持本地生成。 [Genie-TTS](https://github.com/High-Logic/Genie-TTS) |

## 启用

安装 FFmpeg 并确保命令在 PATH。项目根目录执行：

```powershell
uv pip install --python .venv/Scripts/python.exe -e '.[im,voice]'
$tts = Join-Path $env:USERPROFILE 'Documents/ChatGPT/astrbot/scripts/local_tts.py'
.\.venv\Scripts\python.exe $tts start
```

Genie-TTS 沿用 `~/.artificial-life/voice-dispatch/settings.json` 的本机 `tts` 地址和音色配置。正常语音对话只需 Genie-TTS 和项目自己的服务。已初始化的外挂随面板自动启动。

按 [IM 接入](im_setup.md) 启动人工生命服务和需要的平台。任务分发由原生面板连接。

```powershell
$personaId = (Invoke-RestMethod http://127.0.0.1:8771/api/personas).active
.\.venv\Scripts\python.exe -m artificial_life.im_gateway --directory "$env:USERPROFILE/.artificial-life/im" --persona $personaId
```

从已绑定的 QQ 或微信发送一条客户端转写的文字，核对聊天里的文字和音频。使用 `--no-voice-replies` 时只发文字，仍能接收客户端转写。

## 回执和故障定位

- 网关按平台消息去重，任务键来自人设、对话、用户记录和项目序号。相同事件重发返回原任务。工作会话和首轮都用 App Server 的实际标识，`completed` 代表这一轮结束，结果和产物见 Codex。
- 在外挂目录运行 `python server.py status` 可查看最近任务，或在命令后附上来源 ID。拿到 `thread_id` 后使用 `codex://threads/<thread_id>` 打开工作会话。模型 A 查询已记录的状态与成果。
- 若提交或执行结果无法确认，先用状态命令和 Codex 会话核对。外挂会保留 `uncertain` 和已知会话 ID，避免把一次断线变成重复工作。已经排队的任务可在外挂重启后继续。
- TTS 在文字投递之后执行。语音异常时用户仍可收到文字，超长语音读出前 600 字并提示查阅完整文字。网关数据库用 `voice_state` 记录发送状态。

## 代码入口

从 [代码入口索引](code-routing.md) 找到当前问题对应的网关、对话模型、持久队列、Codex 协议或 TTS 入口。

```powershell
python -m pytest -q tests/test_speech.py tests/test_im_transport.py tests/test_im_voice_dispatch.py tests/test_dialogue_runner.py tests/test_chat_status.py tests/test_independent_channels.py tests/test_webui.py
```

