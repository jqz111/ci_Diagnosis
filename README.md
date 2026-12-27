# Agentic CI

## 启动运行分析看板

在项目根目录使用 Python 3.11 或更高版本运行以下命令。

```powershell
python -m pip install -r requirements.txt
python -m streamlit run dashboard.py
```

打开 [本地看板](http://127.0.0.1:8501)。首次使用时在顶部选择或输入公开仓库，按回车确认，点击「同步最新 50 次」。之后打开页面直接显示本地缓存。停止服务可在启动它的终端按 Ctrl+C。

看板从本地最近 500 次尝试中按工作流筛选，再按所选条数截取。重跑的每次尝试单独统计。成功率只统计成功、失败、启动失败和超时，后三者都算失败。折线从早到晚，每一点取截至当次最近 10 个明确结果，样本不足时按实际数量计算。平均耗时和直方图忽略未知耗时。

「只看失败记录」仅过滤下方列表。默认显示最近一次失败，没有失败时显示最新记录。选择任意一行，点击「获取任务」或「刷新任务」查看步骤。同步运行列表不会自动更新任务快照。只有点击「读取日志并分类」才会请求该任务的日志。

## 第 1 课 · 采集数据

读取公开仓库最近的 GitHub Actions 运行，统计结果并保存到 SQLite。只读访问，无需令牌或 AI 服务。

在项目根目录打开 PowerShell，使用 Python 3.11 或更高版本。首次使用时可用 `python -m pip install -r requirements.txt` 安装依赖。

```powershell
python -m app.main psf/requests
python -m app.main https://github.com/psf/requests --limit 5
python -m pytest -q
```

省略仓库名时会提示输入。默认取 20 条，可选 1 到 100 条。GitHub 匿名请求有频率限制。测试使用模拟响应和临时数据库，可离线运行。

## 跟着一条记录读代码

1. 从 [main.py](app/main.py) 的 main 函数开始。先看命令行参数如何传给 fetch_runs。
2. [github_client.py](app/github_client.py) 发送 GET 请求，把返回的 JSON 转成字典，取出 workflow_runs 列表。试着在 main 中获取 runs 后加一行 `print(runs[0].keys() if runs else "空列表")`，看看有哪些字段。
3. [collector.py](app/collector.py) 把每条记录压缩成六个字段。以 [测试样例](tests/test_collector.py) 中的 Lint 为例，status 为 completed 表示执行结束，conclusion 为 failure 才表示失败。queued 还在排队，结果为空，不能算作失败。
4. [database.py](app/database.py) 将记录写入 data/ci.sqlite3。仓库、运行 ID 和尝试次数一起标识一条记录。再次采集会更新同一次尝试，重跑后会新增记录。这里只保存采集时看到的尝试，不回补历史重试。

时间统一用 UTC。耗时按最后更新时间减去运行开始时间估算，显示为分和秒。示例从 00:01:00 到 00:02:05 显示 1:05，排队的一分钟没有计入。后续更新也可能影响估算值。未完成或缺失时间时显示 —。

## 动手练习

把同一条命令跑两遍，再用下面的命令查看累计保存的记录。若期间没有新运行或重试，行数应保持不变。命令行报告只统计本次请求返回的数据。

```powershell
python -c "import sqlite3; db=sqlite3.connect('data/ci.sqlite3'); print(db.execute('SELECT repo, result, COUNT(*) FROM runs GROUP BY repo, result').fetchall())"
```

## 第 2 课 · 定位失败步骤

运行列表会在失败记录下方打印一条可直接复制的命令。也可以手动指定运行 ID 和第几次尝试。默认查看第一次，重跑后请按列表中的编号传入 `--attempt`。

```powershell
python -m app.main psf/requests --run 52010995022
python -m app.main psf/requests --run 52010995022 --attempt 1 --logs
```

一次 Run 可以并行执行多个 Job，每个 Job 包含一系列 Step。先看 [fetch_jobs](app/github_client.py) 如何分页获取指定尝试的任务，再看 [inspect_run](app/inspect_run.py) 如何遍历两层列表。输出用 > 标记失败步骤，步骤编号沿用 GitHub 的原始值，可能不连续。

这个例子里 lint 的第 4 步 Run pre-commit 失败，后续清理步骤成功。检查注释只说明退出码是 1。要判断哪个检查项报错，还要查看具体日志。

加上 `--logs` 才会请求失败任务的日志。匿名读取受限时，可在本机环境变量 `AGENTIC_CI_LOG_TOKEN` 中配置有目标仓库 Actions 读取权限的令牌，仅用于日志请求。不要把令牌写进代码或发到聊天里。日志超过 16 MiB 时停止下载。程序在末尾 64 KiB 中显示最后 8 条错误匹配行，没有匹配时显示最后 8 行。日志不可用时尝试显示前 5 条检查注释。终端输出可能含项目内部信息，分享前请检查。

数据库的 job_snapshots 表按仓库、运行 ID 和尝试编号保存任务与步骤的 JSON 快照。同一次尝试再次查询会覆盖旧快照。日志和注释不会写入 SQLite。

## 第 3 课 · 用错误证据分类

在看板的失败任务中点击「读取日志并分类」，或在命令行使用上面的 --logs 命令。没有日志权限时，可展开「粘贴日志片段进行本地分析」，粘贴去除敏感信息后的错误行，按 Ctrl+Enter。清空后恢复之前的查询结果。看板在当前会话内保留查询结果和摘录。规则分类在本地完成，调用模型需要单独点击发送。

试着对同一条普通失败任务分别输入下列片段。

| 日志示例 | 预期分类 |
| --- | --- |
| ModuleNotFoundError: No module named 'yaml' | 依赖问题 |
| bash: python: command not found | 环境异常 |
| Could not resolve host: github.com | 网络异常 |
| error TS2304: Cannot find name 'foo' | 编译错误 |
| files were modified by this hook | 代码规范检查失败 |
| TimeoutError: timed out after 30s | 执行超时 |
| AssertionError: expected 200 | 测试失败 |
| Process completed with exit code 1. | 证据不足 |

[分类器](app/diagnosis.py) 优先采用 GitHub 明确给出的超时或启动失败状态。其他失败按规则顺序取第一个匹配的类别，显示命中的证据行和排查建议。多种错误同时出现时只展示一个候选类别，日志截断、重试记录和工具输出格式都可能影响判断。请结合原始步骤确认根因。

## 第 4 课 · 只读 AI 诊断助手

可以用支持 Anthropic Messages 协议的服务生成诊断报告。启动看板前在本机环境设置 ANTHROPIC_MODEL，并配置 ANTHROPIC_AUTH_TOKEN（Bearer 认证）或 ANTHROPIC_API_KEY（x-api-key 认证）。若使用兼容服务，还需设置 ANTHROPIC_BASE_URL 为对应 HTTPS 基地址，程序自动补齐 /v1/messages。更改环境后重新启动看板。不要把真实凭据写入仓库。

1. 选择失败任务，先读取日志或粘贴已清理的片段。
2. 在「AI 诊断助手」确认服务域名和模型，展开证据预览。内容包括工作流和任务名、失败步骤、规则结论、证据行与最多 8 行摘录。自动遮盖只能识别部分常见凭据，请自行检查后再发送。
3. 点击「发送证据并生成报告」后，模型可额外请求一次 H1，即同一工作流此前最多 10 次尝试的状态。总计最多两次模型调用，可能收费。助手不会执行命令、修改仓库或自动重跑。
4. 核对报告引用的证据。程序检查编号是否存在，无法保证推理正确。改变证据后需重新生成报告。没有配置模型或服务不可用时仍可使用规则分类。

## 第 5 课 · 失败预测和自动修复

### 下一次运行的风险

打开「失败预测」，点击「同步最近 100 次用于预测」。该页独立使用当前仓库本地最近 500 条记录，不受运行分析页的筛选影响。旧版数据没有保存最后更新时间，再同步时会补齐返回的记录。遇到 GitHub 限流可切换「查看独立演示样本」练习，演示数据不写入数据库。

[预测模块](app/forecast.py) 按工作流名称分组，同名工作流会合并。排除重跑、取消、缺失时间及其他无明确结果的记录。最近最多 30 次有效首次尝试至少要有 10 次，才显示（失败次数 + 0.5）÷（有效次数 + 1）。这是基于历史频率的基线，未使用代码差异或分支信息。

回测把每次创建时间作为预测时点，只使用在此之前已有结果的记录。GitHub 的 updated_at 是结束时间的近似值，后续更新可能使记录推迟进入可用样本。Brier 分数是预测概率与实际值（失败为 1，成功为 0）的平均平方差。记录有限时，分数不能代表长期表现。

### 生成可审核的格式补丁

打开「自动修复」，上传单个 UTF-8 Python 文件或使用示例。填写仓库相对路径，点击「自动修复并验证」。上传文件优先于文本输入，生成精确补丁时建议使用原文件。补丁路径仅支持字母、数字、下划线、点、短横线和目录分隔符 /。

[修复模块](app/repair.py) 在临时目录调用 Ruff 默认格式规则，忽略仓库配置。检查语法树、编译和二次格式化结果，不运行上传的代码，也不会访问目标仓库。仅支持格式问题，不能修复业务逻辑、依赖或运行器故障。不要把本地看板开放给不受信任的上传者。

审阅后可下载修复文件或补丁。在目标仓库根目录使用以下命令仅检查补丁是否适用。

```powershell
git apply --check format.patch
```

确认符合项目约定后再应用补丁并运行目标仓库的测试。项目自身测试需要 Git 和 requirements.txt 中的 Ruff。
