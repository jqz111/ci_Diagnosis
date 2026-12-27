import re

from . import github_client as github
from .database import save_jobs
from .diagnosis import clean, diagnose
from .analytics import FAILED


def evidence(repo, job_id, emit=print):
    log = ""
    messages = []
    try:
        log = github.fetch_log(repo, job_id)
        lines = [clean(line) for line in log.splitlines() if line.strip()]
        errors = [line for line in lines if re.search(r"error|failed|fatal|exception", line, re.I)]
        if lines:
            emit("  日志匹配行" if errors else "  日志末尾")
            for line in (errors or lines)[-8:]:
                emit("    " + line)
            return log, messages
        emit("  日志为空。")
    except RuntimeError as exc:
        emit(f"  日志不可用，{exc}")

    try:
        notes = github.fetch_annotations(repo, job_id)
        if not notes:
            emit("  没有公开检查注释。")
        for note in notes:
            message = str(note.get("message") or "")
            messages.append(message)
            emit(f"  检查注释 {clean(note.get('path', ''))} {clean(message)}")
    except RuntimeError as exc:
        emit(f"  检查注释不可用，{exc}")
    return log, messages


def refresh_jobs(repo, run_id, attempt):
    jobs = github.fetch_jobs(repo, run_id, attempt)
    snapshot = []
    for job in jobs:
        steps = job.get("steps") or []
        snapshot.append({
            "id": job["id"], "name": job["name"],
            "result": job.get("conclusion") or job["status"],
            "steps": [{"number": s["number"], "name": s["name"],
                       "result": s.get("conclusion") or s["status"]} for s in steps],
        })
    save_jobs(repo, run_id, attempt, snapshot)
    return snapshot


def inspect_run(repo, run_id, attempt, logs=False):
    snapshot = refresh_jobs(repo, run_id, attempt)
    print(f"{repo}  运行 {run_id}  第 {attempt} 次尝试  共 {len(snapshot)} 个任务")
    failed = FAILED
    for job in snapshot:
        print(f"\n[{job['result']}] {clean(job['name'])}")
        print(f"https://github.com/{repo}/actions/runs/{run_id}/job/{job['id']}")
        for step in job["steps"]:
            mark = ">" if step["result"] in failed else " "
            print(f" {mark} {step['number']:2}  {step['result']:<12} {clean(step['name'])}")
        if job["result"] in failed:
            if not any(s["result"] in failed for s in job["steps"]):
                print("  GitHub 未标明失败步骤。")
            log, notes = evidence(repo, job["id"]) if logs else ("", [])
            result = diagnose(job, log, notes)
            print(f"  规则分类 · {result.category}")
            print(f"  {result.source} · {result.evidence}")
            print(f"  建议 · {result.advice}")
            if not logs and result.category == "证据不足":
                print("  添加 --logs 可读取日志或检查注释。")
    print("\n任务和步骤已保存到 data/ci.sqlite3")
