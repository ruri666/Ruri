# API 独立版

独立版只需要 Python 3.12+ 和一个兼容 Chat Completions 的模型 API，不需要安装、登录或启动 Codex、dsh、Claude Code，也不需要 MCP SDK。当前已用本机已有 DeepSeek API 真实运行。

## 与插件版的关系

两版共用 `PersistentLifeAgent → PluginService → Lifecycle`、文件记忆、活动树、日程树、Heartbeat、HTTP/MCP 工具和同一个 Web UI。只有执行适配器不同：`CodexHost` 调用 Codex CLI，`APIHost` 直接请求模型；提示合同与结果校验也共用。维护摘要目前沿用带来源的确定性摘录，不额外调用模型做语义压缩。

| 实例 | 界面 | 记忆与产出 | Windows 登录任务 |
| --- | --- | --- | --- |
| Codex 版 | http://127.0.0.1:8768/ | D:/memory | ArtificialLife-LinDeng |
| API 独立版 | http://127.0.0.1:8769/ | D:/memory/standalone | ArtificialLife-LinDeng-API |

本机 API 实例沿用林灯的人格设定，独立记录实际经历，没有把 Codex 版的成果冒认为自己的成果。两个实例不共享写入根。若只运行一版，可以停止原服务后，以另一执行模式打开同一个 root；单写入 lease 会拒绝同时打开同一根目录。

## 配置与启动

在项目目录执行。API 版运行只安装本体即可，`.[test]` 用于开发测试，`.[mcp]` 仅用于 MCP 客户端。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
# 已有同名环境变量时，无需再次设置；这里仅示意，不写入文件：
$env:DEEPSEEK_API_KEY = '你的 API key'
New-Item -ItemType Directory -Force D:/memory/standalone/config | Out-Null
Copy-Item examples/api.example.json D:/memory/standalone/config/api.json
.\.venv\Scripts\python.exe -m artificial_life.daemon --engine api
```

`--engine api` 默认 root 为 `D:/memory/standalone`，端口8769；`--root`、`--port`、`--interval` 可覆盖。配置文件默认 `ROOT/config/api.json`，也可用 `--api-config` 指定。`--timeout` 可覆盖配置中的请求超时。

```json
{
  "base_url": "https://api.deepseek.com",
  "model": "deepseek-v4-flash",
  "key_env": "DEEPSEEK_API_KEY",
  "timeout": 120,
  "max_tokens": 4096,
  "json_mode": true,
  "use_env_proxy": false
}
```

替换供应商时改 `base_url`、`model`、`key_env`，base_url 为追加 `/chat/completions` 之前的地址，可包含 `/v1`。密钥只从指定环境变量读取；配置和执行日志不保存密钥。API 不支持 `response_format` 时设置 `json_mode:false`，仍要求模型输出同一 JSON 合同并在本地校验。不支持 Chat Completions 的原生协议需要另加适配器。

常驻 API 版默认直接连接（`use_env_proxy:false`），避免继承启动它的聊天环境中可能失效的临时代理。本机跨日检查发现并修复过继承代理导致的 SSL EOF 故障；直接请求和恢复工作已复测。确实需要系统/环境代理的网络可设置 `use_env_proxy:true`，并保证该代理长期有效。

```powershell
# 后台常驻、异常重启、当前用户登录启动：
.\scripts\install_lifecycle.ps1 -Engine api
# 停止并禁用 API 版登录任务，保留记忆：
.\scripts\stop_lifecycle.ps1 -TaskName ArtificialLife-LinDeng-API
```

登录启动要求密钥在 Windows 用户/机器环境中可用。仅在当前 PowerShell 设置 `$env:...` 不会自动持久化到下次登录；安装脚本不会代为保存密钥。本机已有用户级 DeepSeek 环境变量，已验证任务启动能读到它。

## 生命周期和界面

打开界面即可对话、查看两种记忆层次、活动树、日程树、Heartbeat、执行环境和模型。界面关闭后服务继续运行。没有用户消息时自主规划2–4步，按窗口完成工作、保存成果、记忆与来源，再继续下一轮；默认自主工作与心跳周期均30分钟，等待期间不会每秒调用模型。

用户消息持久化后由独立DialogueWorker生成回复，不打断自主活动。用户需求成为后续自主模型规划的上下文，不直接插入优先活动树。两通道各有取消信号；API取消后丢弃对应迟到结果，不把它提交为事实；已到供应商的请求可能仍完成并计费。本地最多两个在途HTTP连接槽。故障在各自通道内重试，不创建伪完成成果。详见independent_channels.md。

`trees/*` 是可重建视图，Raw/Timeline 只追加；核心记忆、来源摘要分别在 `memory/`，实际作品在 `works/autonomous/`。完整请求上下文、脱敏响应、校验结果或错误在 `runtime/executions/`。API 版也可通过 MCP `--connect http://127.0.0.1:8769` 暴露同一17工具，但这是可选客户端能力。

## 验证范围与边界

Chat Completions 的 JSON 模式不能保证严格遵守字段集合。适配器将模型多余的字段记录在执行目录的 `normalization.json`，并只把五个合同字段交给核心校验；原始脱敏响应仍保留。缺失字段、错误类型、无效步骤仍拒绝，不自动补齐或转换，不执行任何额外字段所描述的命令。

测试使用本地 HTTP 服务验收真实请求格式、环境密钥读取、可替换模型、规划→产出→回复→恢复→跨步完成、重启、无效输出、HTTP错误脱敏及慢请求打断。测试禁止启动外部子进程，验证 API 模式和启动入口均不调用 Codex。在线验证单独使用本机 DeepSeek，证据在实例 `runtime/api-verification.json`。

当前自主执行支持创作、整理和复盘的文本成果，文件落盘由确定性代码完成。任意 shell、浏览器外部操作、工具选择循环、长期无限历史预算和摘要语义质量验证尚未实现。通用兼容接口已测试，未对所有供应商逐一实测。其他恢复、隐私与事务保证见主 README；已注册 Windows 登录任务不代表已经实际重启 Windows 验证。

DeepSeek JSON 配置依据[官方 JSON Output 文档](https://api-docs.deepseek.com/guides/json_mode/)。
