# QQ／微信对话入口

这是此前为 AstrBot 提供的兼容入口。人工生命项目自己的配置页和独立接入方式见
[消息接入说明](../../docs/im_setup.md)。继续部署这个旧适配器时，需在 AstrBot 的 Python
环境安装本项目的 `artificial-life-agent` 包，供它导入共用的队列实现。

这是 AstrBot 平台适配器与 Artificial Life 服务之间的文本消息桥接插件。
QQ／微信里的用户消息进入原有 `dialogue_begin`，由原来的独立 DialogueWorker
和原宿主模型生成并提交回复。插件不调用 AstrBot 模型、不更换人设、不控制活动、
不写历史事实，也不把计划当执行结果。网页仍可同时查看状态与记忆。

## 支持路径

- QQ：AstrBot `aiocqhttp`（例如现有 NapCat / OneBot）。
- 微信个人聊天：AstrBot `weixin_oc` 适配器，先在 AstrBot 平台面板扫码连接。
- 企业微信：`wecom` / `wecom_ai_bot` 使用 AstrBot 的会话发送接口。
- QQ 官方机器人不在本版本范围；当前 AstrBot 的 `Context.send_message` 不支持它。
- 当前桥接范围是文字，不处理图片、语音、文件、工具审批或生命周期控制命令。

## 本机接入

1. 启动已有 Artificial Life 服务和宿主 worker。当前原生交互入口：

   ```powershell
   .\start-life.cmd
   ```

   首先确认网页能真正回复；MCP 服务本身不会唤醒关闭的宿主。

2. 把本目录复制到 AstrBot 的 `data/plugins/astrbot_plugin_artificial_life`，
   在面板重载这个插件。无需升级 AstrBot 或 NapCat。
3. 在插件设置填写 `service_url`、固定的 `persona_id` 和 `allowed_sessions`，再启用。
   Windows 本机 AstrBot 使用 `http://127.0.0.1:8771`；现有 Docker Desktop
   容器使用 `http://host.docker.internal:8771`。保持人工生命服务只监听回环地址。
4. `allowed_sessions` 是 AstrBot 的完整 `unified_msg_origin`，不是单独的 QQ 号、
   微信昵称或用户 ID。从 AstrBot 会话管理复制目标聊天的值。空列表不接入任何聊天。
   群聊还要求当前机器人被唤醒或 @；不会截走其他群消息。
5. `conversation_id` 留空时，每个完整平台会话哈希为独立记忆分支，QQ 和微信不串。
   只有确实要与网页共享同段聊天时填 `default`；此时所有已允许会话共享这段记忆。
   原有 AstrBot 对话上下文不会自动导入。

已接入会话的普通消息会停止进入 AstrBot 后续默认模型管线，避免双重回复。
AstrBot 其他插件的拦截优先级仍需在真实实例验收；不要同时开启另一个会话接管插件。
修改人设绑定后应重载本插件，目标服务当前人设必须匹配；切换不匹配时拒绝转发。

## 可靠性和证据

消息先写本地 SQLite 队列，按平台会话＋消息 ID 去重，远程重复提交也不会重复记忆。
原核心只允许一个待处理对话轮次；桥接层把后续输入排队，保留这个约束。
回复只在核心实际 commit 后发回，排队或接收成功不会伪装成助手发言。
撤销允许的聊天后，其旧回复不再投递。人设、平台实例、私聊／群聊都参与绑定。
文本超过 1500 字符按顺序分段，段落进度持久化。

数据位于 AstrBot 的 `data/plugin_data/astrbot_plugin_artificial_life/bridge.sqlite3`。
`queued/pending/ready/sent/cancelled/uncertain` 分别记录排队、生成、可发、已发、取消和
投递结果不确定。平台发送异常或发送中进程崩溃时保留 `uncertain`，不自动重发；
人工核对目标聊天后才能决定补发，不能保证平台外部操作的 exactly-once。
服务端 `runtime/im-inbox` 的 `reserved` 表示入站期间崩溃，需要与原始用户记录核对，
不会自动重复录入历史。不要删除这些记录来“修好”重复投递。

自动验证覆盖真实本地 HTTP、延迟提交、重启、去重、隔离及取消，不代表 QQ／微信
真实账号已经收发成功。真实验收需要：目标账号在线、准确会话白名单、QQ 发一条、
微信发一条，检查原聊天回复、核心对应会话记录，并确认自主活动未被对话暂停。

## 参考

接入方式参考本机 AstrBot 4.29.0 平台事件和 Context.send_message 实现，以及
[DSH IM Connect](https://github.com/MichengAI/dsh-im-connect/blob/main/README.zh-CN.md)
按聊天绑定会话、宿主负责生成、平台负责收发的机制。没有复制第三方实现。
