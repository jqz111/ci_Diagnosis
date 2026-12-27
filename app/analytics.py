from statistics import mean


FAILED = {"failure", "timed_out", "startup_failure"}


def summary(rows):
    success = sum(r["result"] == "success" for r in rows)
    failures = sum(r["result"] in FAILED for r in rows)
    decided = success + failures
    durations = [r["seconds"] for r in rows if r["seconds"] is not None]
    return {
        "rate": success / decided if decided else None,
        "success": success,
        "failed": failures,
        "average": round(mean(durations)) if durations else None,
    }


def trend(rows):
    # 输入按时间倒序。每个点只使用该次及之前的最近十次明确结果。
    points, window = [], []
    for row in reversed(rows):
        if row["result"] not in FAILED | {"success"}:
            continue
        window = (window + [row["result"] == "success"])[-10:]
        points.append({"序号": len(points) + 1, "成功率": sum(window) / len(window),
                       "工作流": row["name"], "时间": row["created"], "样本": len(window)})
    return points


def distribution(rows):
    bins = ["< 30 秒", "30–60 秒", "1–3 分", "3–5 分", "≥ 5 分"]
    counts = dict.fromkeys(bins, 0)
    for row in rows:
        if row["seconds"] is not None:
            index = sum(row["seconds"] >= edge for edge in (30, 60, 180, 300))
            counts[bins[index]] += 1
    return [{"耗时": label, "次数": n} for label, n in counts.items()]
