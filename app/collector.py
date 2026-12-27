from collections import Counter
from datetime import datetime


def duration(run: dict) -> int | None:
    """用最后更新时间估算已完成运行的耗时，单位为秒。"""
    start, end = run.get("run_started_at"), run.get("updated_at")
    if run["status"] != "completed" or not start or not end:
        return None
    elapsed = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    seconds = int(elapsed.total_seconds())
    return seconds if seconds >= 0 else None


def collect(runs: list[dict]) -> list[dict]:
    rows = []
    for run in runs:
        # status 是运行阶段，conclusion 才是完成后的结果。
        result = run.get("conclusion") or run["status"]
        rows.append({
            "id": run["id"],
            "attempt": run.get("run_attempt", 1),
            "name": run.get("name") or "未命名工作流",
            "result": result,
            "seconds": duration(run),
            "created": run["created_at"],
            "finished": run.get("updated_at") if run["status"] == "completed" else None,
        })
    return rows


def report(repo: str, rows: list[dict]) -> str:
    counts = Counter(row["result"] for row in rows)
    main = counts["success"] + counts["failure"] + counts["cancelled"]
    lines = [
        f"{repo} | 最近 {len(rows)} 次运行",
        f"成功 {counts['success']}  失败 {counts['failure']}  "
        f"取消 {counts['cancelled']}  其他或未完成 {len(rows) - main}",
    ]
    if not rows:
        return lines[0] + "\n暂无 GitHub Actions 运行记录。"
    lines.append("创建时间 (UTC)    结果            估算耗时  工作流")
    for row in rows:
        seconds = row["seconds"]
        elapsed = "—" if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"
        date = row["created"][:16].replace("T", " ")
        lines.append(f"{date}  {row['result']:<14}  {elapsed:>7}  {row['name']}")
        if row["result"] == "failure":
            lines.append(f"  https://github.com/{repo}/actions/runs/{row['id']}/attempts/{row['attempt']}")
            lines.append(f"  python -m app.main {repo} --run {row['id']} --attempt {row['attempt']} --logs")
    return "\n".join(lines)
