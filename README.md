# Agentic CI

## 启动运行分析看板

在项目根目录使用 Python 3.11 或更高版本运行以下命令。

```powershell
python -m pip install -r requirements.txt
python -m streamlit run dashboard.py
```

打开 [本地看板](http://127.0.0.1:8501)。首次使用时在顶部选择或输入公开仓库，按回车确认，点击「同步最新 50 次」。之后打开页面直接显示本地缓存。停止服务可在启动它的终端按 Ctrl+C。

看板从本地最近 500 次尝试中按工作流筛选，再按所选条数截取。重跑的每次尝试单独统计。成功率只统计成功、失败、启动失败和超时，后三者都算失败。折线从早到晚，每一点取截至当次最近 10 个明确结果，样本不足时按实际数量计算。平均耗时和直方图忽略未知耗时。

「只看失败记录」仅过滤下方列表。默认显示最近一次失败，没有失败时显示最新记录。选择任意一行，点击「获取任务」或「刷新任务」查看步骤。同步运行列表不会自动更新任务快照。看板不下载日志，详细日志仍用下方命令行工具。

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

数据库的 job_snapshots 表按仓库、运行 ID 和尝试编号保存任务与步骤的 JSON 快照。同一次尝试再次查询会覆盖旧快照。日志和注释只显示在终端。
