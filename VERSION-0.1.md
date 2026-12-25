# v0.1 重构前基线

本标签保存当时的主项目与独立任务分发服务源码。版本号指仓库快照，Python 包沿用原有版本号。

主程序仍按原布局从同级目录启动分发服务。全新检出后，在仓库根目录用 PowerShell 将本版服务放到相邻目录。仅在相邻目录不存在时运行，已有服务请保留。

```powershell
Copy-Item -LiteralPath .\components\life-voice-dispatch -Destination ..\life-voice-dispatch -Recurse
```

参见 [主项目说明](README.md)、[分发服务初始化](components/life-voice-dispatch/README.md) 和 [模型配置](docs/model-routing.md)。本版不携带用户人设工作区、历史会话、账号凭据、模型登录或评测记录。
