"""按工作流估计下一次首次尝试失败的概率，并按时间顺序回测。"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

from .analytics import FAILED

MINIMUM = 10
WINDOW = 30


def example():
    """仅供界面演示，绝不混入数据库。"""
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for name, failures in [("示例 · 单元测试", {3, 11, 20, 25, 28, 31, 34}),
                           ("示例 · 静态检查", {9, 24})]:
        for i in range(36):
            date = start + timedelta(hours=i)
            yield dict(id=i, attempt=1, name=name, created=date.isoformat(),
                       finished=(date + timedelta(minutes=3)).isoformat(),
                       result="failure" if i in failures else "success")


def estimate(history):
    # Jeffreys 平滑，避免有限样本得到绝对的 0% 或 100%。
    return (sum(history) + 0.5) / (len(history) + 1)


def forecasts(rows):
    groups = defaultdict(list)
    for row in rows:
        group = groups[row["name"]]
        if (row["attempt"] == 1 and row["result"] in FAILED | {"success"}
                and row.get("finished") and row["finished"] >= row["created"]):
            group.append(row)

    results = []
    for name, group in groups.items():
        ordered = sorted(group, key=lambda r: (r["finished"], r["id"]))
        errors = []
        for target in ordered:
            # 同时运行的任务可能在预测时还没有结果。
            known = [r["result"] in FAILED for r in ordered if r["finished"] < target["created"]]
            if len(known) >= MINIMUM:
                prediction = estimate(known[-WINDOW:])
                errors.append((prediction - int(target["result"] in FAILED)) ** 2)
        recent = [r["result"] in FAILED for r in ordered[-WINDOW:]]
        results.append({
            "name": name, "count": len(recent), "failed": sum(recent),
            "risk": estimate(recent) if len(recent) >= MINIMUM else None,
            "backtests": len(errors), "brier": mean(errors) if errors else None,
        })
    return sorted(results, key=lambda r: r["risk"] if r["risk"] is not None else -1, reverse=True)
