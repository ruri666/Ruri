# 独立验收侧

> 2026-11-02 已停用：以下为历史流程说明，不再要求执行、冻结、归档、生成评分表或独立判分。

此目录不导入 `artificial_life`、运行脚本、业务校验器、模型或第三方库。
运行系统不导入此目录，不调用判分入口，不写验收报告。唯一接口是保存后的文件协议。
生产侧的软建议与验收侧的判定分别管理；允许提交未核实声明不代表验收会将其判为有证据。

执行前用 `case.py` 创建新 case，冻结标准、评判代码、独立计时器和用户评审表并输出 SHA256。
之后用该 case 中的 `observer.py` 启动显式生产命令。计时器只等待进程结束，最后一次复制产物，
不巡查内容、不发夹具消息、不参与活动选择。冻结的 `verify.py` 对该副本只读评判，报告写在副本外。

```powershell
python -I acceptance/case.py artifacts/new-acceptance-case
python -I artifacts/new-acceptance-case/observer.py --case artifacts/new-acceptance-case --evidence-source artifacts/new-trial -- python artifacts/new-trial/run_affect_trial.py artifacts/new-trial
python -I artifacts/new-acceptance-case/verify.py --case artifacts/new-acceptance-case
python -I -m unittest discover -s acceptance/tests
```

标准从用户要求独立定义，不读取生产侧阈值、配置或自报“通过”。例：失败后的等待也计入分派间隔；
疲劳数值变化不能代替疲劳场景覆盖；出现负面情绪不能代替正面情绪覆盖；工具返回成功不能证明成果有价值。
2秒分派容差、情绪/疲劳覆盖范围是此版明确列出的测量约定，可在新试验开始前审核调整，不能在看到结果后放宽。

`final.json`、`process.json`、原始 Timeline、原始 Raw 记录、工具回执和产物是输入协议；
时间线校验算法按文档化字节格式独立实现，不调用业务 `TimelineEvent`、`PlanStore`、`TextTreeStore` 或状态 reducer。
无独立观察记录的历史试验可作追溯诊断，但不能通过独立时长项。不会覆盖旧报告。

验收只能做到实现、计时、证据和标准的分离，不能凭目录拆分宣称绝对公正或防篡改。
同一 OS 用户仍可能修改源码、seal 和证据；要抵御恶意篡改，须将运行前 seal 交由独立保管者/只读存储保存，
或在单独账户/机器上执行。主观质量与语义事实支持度仍由用户评审，自动结果不会代替用户接受。

旧的 `scripts/verify_*.py` 属于历史诊断/旧测试夹具，依赖业务实现，不能作为此独立验收标准。
新的独立评判入口只有本目录冻结的 verifier。生产采集脚本不再自动调用任何旧评判器。
