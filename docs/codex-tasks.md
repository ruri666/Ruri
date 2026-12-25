# Codex 任务管理

原生面板通过同级目录 life-voice-dispatch 的本机服务执行工作。首次安装在外挂目录执行 `python server.py init --cwd C:\D\code\ai-companion-new`，已有配置可直接双击 ArtificialLife.exe。默认端口 8773，可用运行器的 --dispatch-port 和 --dispatch-directory 指定隔离实例。面板关闭后用户委托仍由外挂执行，面板恢复时读取最新状态。

## 对话入口

网页、QQ、微信按每条原始消息的开头识别 `task:`，兼容大小写和全角冒号。例如 `task: 给上一首歌再写一段副歌`。新建、续作、查询进度、暂停和取消都要带前缀。空指令和正文中的示例不触发。合并消息时，只有带前缀的消息可以提供授权原文。普通聊天不查询项目或任务，不向模型提供分发规则和 actions 字段。已由外部处理的旧回执不重复执行。

## 项目归档

模型 A 通过 project/list 获取本机 Codex 项目名、ID 和目录。先按用户指定的名称、别称和目录匹配，多个候选不能区分时询问。未指定时结合目标、文件和历史选择。旧会话仅限当前人设和对话授权的分发记录，普通桌面聊天不自动接管。

| 意图 | 归档和执行 |
| --- | --- |
| 继续春雨旋律 | 同一 source_id，沿用原 thread 和工作目录 |
| 在 music loop 另做一条鼓轨 | 选择 music_new_loop 的 project_id，在项目首个根目录新开 thread |
| 独立开展气象研究 | project/create 创建项目，thread/start 绑定 projectId |

新项目默认存放在外挂状态目录的 projects 子目录。目录名由项目名与稳定短码组成。项目名称和会话标题分别显示在回执中。自主活动仅使用自己创建的项目。项目目录用于定位工作，不能代替操作权限。当前依赖本机 Codex 实验性项目接口。

## 对话

可以直接说“请研究记忆机制，写报告并尝试实现和验证。另外帮我看一下上次的音乐进度”。A 根据当前消息和所属会话的任务清单输出动作。多阶段交给同一个工作会话，进度查询不启动新回合。名称相似时提供原文件名或回执短码。

“给报告补上验证数据”会在运行中使用 turn/steer，既有任务的新回合走 thread/resume。暂停用 turn/interrupt，恢复会重新开一轮，无法恢复进程内存。取消和结束保留文件及历史。涉及新设备的追加需先暂停再恢复。资源锁由任务声明，未声明的 GUI 操作、外部软件和手动修改不在锁的保障范围内。

“持续改进到今天 18 点”由 A 转为带时区的截止时间，外挂按系统时间检查。提前完成时等五秒再继续，阻塞或失败时通知，截止时中断指定回合。接收时间已过则拒绝。到账时间取决于网络和面板在线状态。

## 执行边界

- 用户任务按人设工作区和对话隔离。只有当前消息中的授权引用能触发控制。A 判断意图和偏差，监测线程只转发已记录的事实。意图识别依赖模型，引用校验无法证明语义。
- 自主调度沿用 Lifecycle。A 在计划和路由边界选择项目、资源和方向。同一活动树复用项目，后续计划可通过 continue_project 延续。Codex 的结构化结果通过 NativeHost 提交到原活动、作品、证据和经验系统，C 负责整理。自主暂停不操作用户会话。
- POST /v1/tasks 使用本地令牌。Dispatch.manage 处理 new、list、get、steer、paused、resume、cancelled、ended。SQLite tasks 保存当前状态，events 保存变更。旧任务凭同人设的原始分发回执绑定，不把未知来源的个人 Codex 聊天交给模型。
- App Server 的计划、工具、消息、文件和回合事件更新进度。completed 仅表示一轮结束，未报告的阶段不能推定完成。面板每两秒核对受跟踪的任务，变化写入原对话和 dispatch.report 时间线。断线不重放工作，重启用 thread/read 核实已知回合，无法核实保留 uncertain。
- 每个执行会话使用 workspace-write。服务不代答额外授权请求。执行器选用 Codex 本机默认模型。模型设置只保存 A、C。

## 实测记录

Windows 本机隔离目录，CLI 0.178.0-alpha.5。两个工作会话同时写出独立文件。追加要求后读回 third，另一会话按时中断。两个声明 windows 的任务排队，暂停释放资源，恢复沿用同一线程，取消返回 interrupted。58 秒持续任务启动五轮后 expired。模拟本地运行状态未结算，重启后用 thread/read 找到 completed。

原生面板通过真实 A 分发两首诗并查询第三首诗的回执，三个文件各四行。自主活动在同一工作会话起草、修改诗歌并提交，C 整理作业完成。跨领域测试首次因目录推断受阻，明确相对目录后原会话写出四行诗和 444。已将执行目录传给 A，文件锁不再作为授权路径传给执行器。未实测手机送达、真实设备竞争和全天运行。

参考 [OpenAI App Server](https://developers.openai.com/codex/app-server/)、[协议源码](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md)、[Anthropic 长程任务实践](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)。
