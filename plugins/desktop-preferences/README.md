# Desktop Preferences

用于自主生命周期的本地偏好采集插件，采用 MIT 许可证。

## 从设置页运行

在人工生命对话页点 **用户偏好采集** 即可打开同一设置页，关闭窗口后回到对话。采集完成时仍通过人工生命服务写入本次采集选定的人设。

在插件目录执行 `python -X utf8 preferences.py settings --open`，或在 Codex 里说「打开偏好采集设置」。在浏览器勾选来源、设置读取深度和整理模型，点击「开始采集并写入记忆」。可以先保存默认设置，也可以直接使用当前表单运行。使用已登录的 Codex CLI。

| 来源 | 页面设置 |
| --- | --- |
| Windows 软件、Android 应用 | 全量，最近 7、30 或 90 天。Windows 全量还包括快捷方式，近期模式采用 MSI 成功安装事件及其他软件登记日期。Android 按首次安装日期筛选。 |
| Chrome、Edge | 每个浏览器分别读取最近 20、50、100 或 250 条页面记录。 |
| Windows 或 Android 的 QQ、微信 | 采集客户端界面提供的会话，无会话数量上限。私聊和群聊分别设置会话数、每个会话正文条数、时间范围和发言者。会话数留空表示不限，填 0 跳过，正文填 0 只保留标题。类型未知的会话跳过正文。部分客户端需打开会话才能确认类型，尝试打开数可能超过最终采纳数。 |
| Windows 系统设置 | 读取插件选定的系统偏好项。 |

Windows QQ、微信需已打开并登录。Windows 采集使用项目依赖中的 `comtypes` 访问客户端窗口，必要时恢复最小化窗口，沿客户端提供的滚动列表继续查找会话。单独运行插件时，请给运行插件的 Python 安装 `comtypes`。Android 使用已授权的 USB 调试连接，保持手机解锁，采集当前界面暴露的会话。正文采集读取已加载、可辨认时间和发言者的消息。打开会话可能触发已读。iPhone 直读尚未实现。

软件采集会结合安装登记和桌面快捷方式，逐项保留识别出的游戏原名。安装记录仅用于说明电脑上有该作品，具体兴趣和使用习惯需要额外证据。

页面按来源显示原始记录、去重线索、送入模型和支持本轮偏好变更的数量。相同站点和标题的浏览记录保留出现次数。每个来源按字符预算分批整理，后一批同时参考先前提取的偏好。跨来源引用会计入各自的支持数。点击「打开偏好文件」可查看全部已保存偏好。

在「定时采集」启用按间隔重新采集，填写分钟数并保存。任务使用保存时选定的人设和来源，设置服务运行期间可关闭浏览器页面。服务重启后会补跑一次已到期的任务。切换人设后，原任务等待原人设再次启用。客户端和设备需在采集时可访问。

## 记忆与运行记录

- `memory/core/user.md` 的 `Stable Preferences` 保存短句，例如「用户对 Arcaea 及音乐游戏相关内容感兴趣」。自主计划和日常对话在下一次构建上下文时读取同一个文件。完整偏好可用 `user_preferences_get` 查询。
- `~/.artificial-life/preference-runs/<运行ID>/` 是原始运行记录。这里保存采集范围、各来源的证据，以及模型输出的判断、置信度和证据 ID。
- 页面发起的手动和定时采集使用同一套整合规则。一致的偏好保留原句，有实质补充可微调，可信新证据与旧偏好明确冲突时才替换旧句。各次替换的旧句和新证据保留在运行记录。
- 已运行的生命周期通过本机工具 API 写入当前人设。服务离线时，插件使用同一个写入器对已选工作区落盘。记忆写入独立于活动排程。

## 代码入口

| 工作 | 文件 |
| --- | --- |
| 设置、手机试读、一次运行 | `settings.html`、`settings.js`、`settings_ui.py`、`page_run.py` |
| 采集范围与来源 | `chat_settings.py`、`workflow.py`、`preferences.py`、`evidence.py` |
| 实时聊天 | Windows 走 `windows_chat.ps1`、`windows_accessibility.py`、`windows_chat.mjs`、`client-chat.mjs`。Android 走 `phone_chat.py`。 |
| 记忆写入与读取 | 项目的 `src/artificial_life/user_preferences.py`、`src/artificial_life/context.py`。 |

代理记忆设计参考了可复用事实提取与去重，以及来自原始记录的精简上下文。[Mem0 实现说明](https://github.com/mem0ai/mem0/blob/main/docs/core-concepts/how-it-works.mdx) · [Anthropic 的代理记忆研究](https://www.anthropic.com/research/components-of-agent-memory) · [OpenAI Agents SDK 示例](https://developers.openai.com/cookbook/examples/agents_sdk/building_reliable_agents_memory_compaction)

采集复用系统的安装记录与界面能力。[Windows Installer 事件](https://learn.microsoft.com/en-us/windows/win32/msi/event-logging) · [Android PackageInfo](https://developer.android.com/reference/android/content/pm/PackageInfo.html) · [Appium UiAutomator2](https://github.com/appium/appium-uiautomator2-driver) · [Windows UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-client-controlpatterninterfaces)
