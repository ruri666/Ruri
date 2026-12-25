# 自主活动插件

Lifecycle 启动时读取记忆根目录的 `config/activity-plugins.json`。未配置时原行为不变。
这与向外提供人工生命工具的 MCP/DSH 插件是两个方向：这里让人工生命调用其他插件。

配置版本为 1，`plugins` 为列表。每项包括：

```json
{
  "id": "videos.search",
  "description": "搜索视频资料，返回标题、ID和来源链接",
  "read_only": true,
  "arguments": {"query": "string"},
  "accepts_input": false,
  "timeout": 10,
  "command": ["C:/path/python.exe", "-X", "utf8", "C:/path/search_adapter.py"]
}
```

每个能力配置一个 ID；同一插件可以注册多个能力。参数精确匹配声明的名称与基本类型。
命令必须由部署者显式配置。模型只看描述和参数，不负责生成可执行命令。
当前只接收只读插件，最多16项，每次最长60秒，输出JSON最多32KiB。

调用协议：进程从 UTF-8 stdin 读取 `{"arguments": {...}, "input": null}`，
把非空 JSON object 写到 stdout，诊断写 stderr，成功退出码为0。
`accepts_input=true` 的能力可接收前序插件的结果对象。
例如已有 B 站插件可以加一个适配器，调用其真实搜索接口并输出这个JSON合同，无需更换规划器。
本仓库示例是离线小资料库，不宣称已接入 B 站服务。

规划结果保留原来的字符串 `steps`；有能力清单时增加 `plugin_actions`：

```json
{"step":2,"capability":"research.notes","arguments_json":"{\"topic\":\"港口\"}","input_from_step":1}
```

步号从1开始，0表示无输入依赖，只能引用同轮更早的插件步骤。所有动作在创建计划前整批校验。
活动执行器运行对应能力，不再调用模型；普通创作步骤可看到同轮已完成插件的结果及回执来源。
结果作为数据，不具有指令权限。调用在 canonical lock 外执行，提交仍由单一事实写入者处理。

每次调用保存请求、原始结果、调用回执（结果指纹、计划、参数与来源）或失败记录。
成功回执按活动ID复用，重试前校验指纹；失败不记为完成。崩溃可能发生在只读调用与回执提交之间，因此只读插件可能被重新调用。
取消会终止直接插件进程。插件适配器应保持单进程、不得派生后台任务；本版不提供任意第三方进程树沙箱。
插件配置在重启后生效，计划执行时配置须保持稳定。

验收方式和用户评分表见 `plugin_activity_acceptance.md`。
