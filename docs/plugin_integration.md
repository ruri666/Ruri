# 0.4 持续生命周期接入

客户端（MCP/UI）连接 http://127.0.0.1:8768 的常驻服务，不拥有其寿命。默认 MCP 启动连接该端点；显式 --root/--standalone 仍提供被动调试模式。

新增工具 structure_get 返回四类结构；lifecycle_control(action=pause/resume) 控制自主工作。HTTP /api/structures 与同一工具一致。原来的15工具仍兼容。

执行层 Host.run(request, cancel) 接收 plan/work/reply 任务及带来源context，输出经过schema校验的结构化结果。CodexHost使用官方codex exec、ephemeral和read-only sandbox；APIHost直接调用可配置模型的Chat Completions API，两者复用提示与结果校验。全文正文由服务落盘。后续dsh及其他agent替换Host适配器，不替换记忆/活动/日程。

API版无需现有agent或MCP：`artificial_life.daemon --engine api` 默认使用 D:/memory/standalone、8769端口。可选MCP客户端使用 `--connect http://127.0.0.1:8769`。操作与配置见 [standalone.md](standalone.md)，同一根目录仍只能有一个写入服务。

常驻daemon有独立Lifecycle与DialogueWorker线程，锁不跨模型调用。用户begin只保存输入并通知对话通道，不取消或暂停自主工作。对话提交进入后续自主规划上下文，不能直接插入优先活动。lifecycle_control和dialogue_control分别控制各自通道。进程故障由supervisor重启；详见independent_channels.md。

plans/schedule.json 为canonical计划，parent_schedule_id支持父子时间窗口；plans/schedule_tree.json与trees/*可重建。记忆仍保留Raw、Core和来源引用。实际执行记录不从时间窗口推算。

本轮只修改源码和常驻服务，不重新安装Codex插件，不修改其他客户端注册。更早0.2格式及验证记录见版本历史；当前运行方式和边界以README.md为准。
