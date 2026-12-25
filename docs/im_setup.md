# 人工生命 QQ 与微信接入

QQ 和微信的客户端转写、Genie-TTS 回复与可选的 Codex 任务分发见 [语音链路](voice_task_dispatch.md)。

本机配置页在 `http://127.0.0.1:8772/`。它直接使用人工生命服务的 `dialogue_receive`
与 `dialogue_status`，由原对话通道生成回复。本体、QQ 和微信共享当前人设的 `default` 会话，平台投递队列各自独立。

## 启动

用 `ArtificialLife.exe` 或 `start-life.cmd` 打开默认工作区的面板（8771）。已有绑定和模型配置时，面板自动启动接入服务（8772）。QQ 使用本机 Docker Desktop 和已有的 Compose 配置及镜像。微信使用 iLink。首次配置模型后也会启动已绑定的网关。面板切换人设时，新消息归入当前人设，旧队列保留原归属。关闭面板服务时网关随之退出，Docker 容器独立运行。

首次绑定时，先运行本体，再从项目目录手动启动接入服务。手动模式固定使用命令指定的人设。绑定后退出手动进程并重启本体。

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[im]'
.\.venv\Scripts\python.exe -m artificial_life.im_gateway --directory "$env:USERPROFILE\.artificial-life\im" --persona lindeng
```

QQ 使用专用 NapCat 容器 `artificial-life-napcat` 和独立配置、登录数据。网关第一次启动会生成
NapCat 配置。在已有本地 NapCat 镜像的电脑上可运行：

```powershell
docker compose --env-file "$env:USERPROFILE\.artificial-life\im\compose.env" -f .\compose.im.yml up -d --pull never
```

`compose.env` 设置 `LIFE_NAPCAT_IMAGE` 为本机已有镜像名称，`LIFE_IM_DIRECTORY` 为网关数据目录。
从接入页复制面板登录令牌，打开专用 QQ 登录页，扫码登录一个用于人工生命的机器人账号。
回到接入页填入与机器人聊天的个人 QQ 号，绑定后从该账号发一条私聊来验收。

本体按时间显示三端记录，可点击“查看更早的消息”向前翻页。本体对话只在本体显示。QQ 和微信各自只收到对本平台来信的回复。历史独立频道保留原样。逻辑会话按人设和 conversation_id 隔离，模型按轮从已提交记录重建上下文。

微信在接入页直接生成二维码，用手机微信扫码确认。绑定接收该账号的私聊文字和语音。装好语音依赖后，已提交的回复会先发送文字，随后发送 Genie-TTS 的 MP3 文件；QQ 使用原生语音消息。可用 `--no-voice-replies` 关闭移动端的语音回复。
网关直接连接本机 NapCat 和腾讯 iLink。系统代理无需修改。
两个通道均需要平台真实登录后才能验证手机收发。

配置、登录凭证与投递队列保存在网关数据目录。平台接口参考 [OneBot 11](https://github.com/botuniverse/onebot-11/blob/master/communication/http-post.md) 和 [腾讯微信 iLink 插件](https://github.com/Tencent/openclaw-weixin)。
