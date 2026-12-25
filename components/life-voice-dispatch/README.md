# Codex 任务服务

首次安装运行 `python server.py init --cwd C:\D\code\ai-companion-new`，已有设置无需初始化。登录 Codex 后由原生面板自动启动，或运行 `python server.py serve`。默认读取 `~/.artificial-life/voice-dispatch` 的 settings.json 和 token，仅监听本机 8773。工作模型由 Codex 自身配置决定。tts 设置保留。

用 `python server.py status` 查看最近任务，附加来源 ID 查询单项。用 `python -m unittest -v` 运行测试。协议和使用说明见[主项目](../ai-companion-new/docs/codex-tasks.md)。
