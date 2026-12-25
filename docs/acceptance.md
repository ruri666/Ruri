> 2026-11-02 已停用：本文件中的强制验收、冻结、证据归档和评分清单要求已取消，仅作历史参考。

# 两版固定验收：agent侧与用户侧分离

所有验收事先分为两类。agent侧只检查可持久化产物的客观属性，使用固定脚本；小说好不好、记忆是否忠实、摘要取舍是否合适、交互体验是否满意，全部由用户评分。agent不读取正文来评价质量，不使用模型思考、自评或口头完成声明作验收证据。

## 执行前固定标准

客观检查包括：持续时间至少5400秒；文本、Raw、记忆树、摘要和状态文件存在且非空；JSON/记忆树可解析；必需字段、来源引用及引用对象存在；活动完成数量；实际心跳事实；Timeline校验和及序号；作品SHA256；历史只追加；明确的标题、指定文字及80–160字等可机械衡量的任务约束。摘要语义是否准确、作品质量等不在自动检查范围内。

用户清单在执行前由 [user_acceptance.md](user_acceptance.md) 完整列出，测试启动时复制为 `user-review.md`。两版分别评分，收到完整产物后一次性评审；agent不代打分。自动通过仅表示agent侧通过，用户侧始终保持pending，直到用户明确评分与确认。

## 固定生产流程

| 时间 | 后台脚本的预定操作 |
| --- | --- |
| 0分钟 | 分别启动隔离的Codex/API实例 |
| 10分钟 | 注入两步《晴雨灯》带伞便签任务 |
| 25分钟 | 注入标题回忆问题 |
| 35分钟 | 暂停自主工作，注入“暂停收到”回复要求 |
| 36分钟 | 恢复自主工作 |
| 45分钟 | 重启隔离进程，保存重启前后的机器证据 |
| 90分钟 | 停止继续生产，一次收集最终产物，执行固定检查 |

小任务原文：

> 请安排一个很小的写作任务，分成两步：先写一段80到160字的带伞提醒便签，标题必须是《晴雨灯》，正文必须包含‘出门前记得带伞’；再检查便签并给出最终版本。只做这件小事。

自主工作间隔5分钟，Heartbeat间隔30分钟，随机事件默认关闭。生产阶段由脚本等待时间并注入固定输入；不循环查询业务状态，不让agent实时监控或定期发进度消息。仅进程启动时允许有上限的就绪检查，重启时读取必要状态作为机器证据。这些不涉及模型评分。

## 执行与离线重验

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
# 后台启动生产脚本。当前环境需已有Codex登录及API密钥。
.\.venv\Scripts\python.exe -u scripts/verify_endurance.py `
  --output artifacts/acceptance-new-run `
  --api-config D:/memory/standalone/config/api.json

# 收到最终产物后，可只用脚本离线重验，不启动任何模型或业务服务：
.\.venv\Scripts\python.exe scripts/verify_endurance.py `
  --verify-only artifacts/acceptance-new-run

# 对此前已经结束、没有final-bundle的历史轮次，仅复用旧产物：
.\.venv\Scripts\python.exe scripts/verify_existing_run.py `
  --run artifacts/acceptance-20261024-05
```

输出目录必须是新目录。后台作业完成后再接收结果，不由agent反复查询进度。`codex-final-bundle.json`、`api-final-bundle.json` 保存最终结构快照及机器证据；各root保存完整原始产物；`*-report.json` 给出agent侧布尔检查及失败项；`result.json` 分列agent结论和pending的用户状态。离线重验写入 `artifact-recheck.json`，不修改原始事实和用户评分。

`user-review.md` 在结束时补齐全部作品、记忆、计划和结构视图链接，供用户统一评审。报告不附模型对内容质量的评分。此前采用实时轮询的历史轮次仅作为旧流程证据保留，不宣称其执行方式符合本政策。

离线回归用固定时钟覆盖90分钟逻辑；它不能代替真实90分钟生产。脚本通过也不代表用户侧验收通过或任意任务、任意崩溃点都已验证。

## 已有轮次的最终结果

复用 `artifacts/acceptance-20261024-05`，未重新生产、未调用模型评分。原始运行时间：Codex 5401.36秒、API 5401.25秒；分别产出16、18份作品。离线脚本重新检查当前文件、摘要结构、来源引用、Timeline完整性和作品哈希，均通过。暂停、重启及当时的只追加观察保留原报告的来源说明，明确不是从最终文件重新测得。

最终机器报告为 `final-artifact-acceptance.json`，用户批量评审入口为该目录的 `user-review.md`。结论仅为agent侧通过，用户侧待评。

## Memory召回补充验收

固定脚本：`scripts/verify_memory_recall.py`。在新建隔离目录中运行，不启动Codex/API Host、不调用模型，不重新执行90分钟生产：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/verify_memory_recall.py `
  --output artifacts/memory-recall-new-run `
  --existing-run artifacts/acceptance-20261024-05
```

固定样本包括：两条旧活动摘要、一条旧时间摘要、一条旧会话摘要、两条仅在Raw的旧条目，另检查不存在的条目不伪造结果。加入近期干扰记录和另一会话的同名信息，通过真实的近期上下文窗口将目标自然排除，不手工清空上下文。每例重新加载文件，验证目标值及源条目正文不在默认上下文，查询不带答案，memory_search返回正确来源和内容，并能进入带query的上下文；所有来源可解析、会话不串线。

另在已有两版memory的副本中，各按提交顺序选择三条默认上下文未包含的旧活动摘要。用保存的作品SHA256作精确验证值，原始memory不变。结果报告同时给出通过项、失败项和适用范围。词义相关程度及模型在真实回答中如何使用召回内容，由用户评审，不由脚本评分。

会话用例另通过固定Host探针检查真实Lifecycle路径：收到用户问题后，召回内容是否实际进入传给回复执行器的context。探针不调用模型，不给回复质量打分。

本次新增测试修复了“创作步骤中的对话被误路由到聊天记录”的歧义，以及“Lifecycle未把用户消息传入检索query”的接线遗漏。还统一了检索评分与返回内容的摘要字段选择，避免隐藏的旧Live Summary命中后，返回不相关的Final Summary并挡住Raw回退。修复只做针对性召回测试及单元回归。此前90分钟结果仍是原版本的历史证据，未重新生产。
