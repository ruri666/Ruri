# DeepSeek Harness 执行版

使用真实 dsh headless 作为 Host；不等同于只调用 DeepSeek 模型API的独立版。
生命周期、Heartbeat、记忆、日程、插件调度全部复用共享核心，DSH仅返回本轮规划、正文或回复。

```powershell
.\.venv\Scripts\python.exe -m artificial_life.daemon --engine dsh
```

默认记忆根目录 `D:/memory/dsh`、界面 `http://127.0.0.1:8770`。
与 Codex 的 `D:/memory:8768` 和 API 的 `D:/memory/standalone:8769` 分开。
默认自主间隔30分钟；`--interval`、`--timeout`、`--supervise`、暂停/恢复和用户打断均沿用既有机制。

需要已安装的 dsh headless profile，以及该 profile 可用的模型凭据。本次使用现有环境变量，不复制密钥。
自动定位本机桌面版内置CLI；其他安装可在 ROOT/config/dsh.json 显式配置：

```json
{
  "profile": "headless",
  "command": ["C:/D/software/dsh/DeepSeek Harness.exe", "--expose-internals", "C:/D/software/dsh/resources/app.asar/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js"]
}
```

可用 `--dsh-config` 指定文件。command为argv列表，不是shell表达式；普通Node无法读取app.asar，桌面版需Electron Node模式。
默认选择用户headless profile的模型，本体不嵌套调用其他模型。

每次宿主运行使用独立session和局部patch，关闭自动标题模型、额外工具、子agent和重试插件。
DSH原始事件、错误和响应保存在 ROOT/runtime/executions；无需模型直接写canonical记忆。
错误终态、缺失final、多步或直接工具调用均拒绝提交。超时/取消会终止整棵宿主进程树。
已存在的外部profile配置不会被修改；用户自定义profile若新增未知工具，本适配器会在事件解析时拒绝其直接调用。

插件能力配置仍为 ROOT/config/activity-plugins.json，见 [接入合同](activity_plugins.md)。
DSH在规划时看能力清单，插件进程由Lifecycle执行；前序回执可供后序插件和创作活动使用。

仓库内 `plugins/dsh-artificial-life` 是面向DSH聊天客户端的MCP连接模板，默认指向8770。
它与自主执行Host分工不同；常驻服务持有唯一writer lease，MCP客户端只用 --connect。
生成本机连接配置时可指定 `scripts/package_plugins.py --dsh-connect http://127.0.0.1:8770`。
本次不修改全局客户端注册，不启动正式记忆根目录的服务。

固定真实验收（40分钟上限，3次宿主调用，完成即结束）：

```powershell
$env:PYTHONPATH='src'
.\.venv\Scripts\python.exe -X utf8 scripts/verify_plugin_activities.py --engine dsh --run artifacts/dsh-acceptance-YYYYMMDD-01
# 已有最终产物可以离线重验，不调用模型：
.\.venv\Scripts\python.exe -X utf8 scripts/verify_plugin_activities.py --engine dsh --verify-only --run artifacts/dsh-acceptance-YYYYMMDD-01
```

执行前标准与全部用户评分项目见 [dsh_acceptance.md](dsh_acceptance.md)。
这是一轮轻量功能验收，不证明已完成40分钟连续运行、真实B站集成、任意插件兼容性或桌面UI验收。

2026-10-26 真实本机验收：`artifacts/dsh-acceptance-20261026-01`，24项客观检查通过，
耗时19.1秒，真实headless调用3次；输入12,684 tokens（缓存输入1,664），输出1,082。
失败与成功日志保留在隔离根目录。全量124项回归及另补的1项启动入口测试均通过，
DSH专项9项全部通过；主观项目仍待用户在该目录的用户评分表中验收。
