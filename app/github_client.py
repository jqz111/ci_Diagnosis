import os
import re

import requests


def parse_repo(value: str) -> str:
    """只提取仓库名，所有网络请求都发往固定的 GitHub API 地址。"""
    value = value.strip().removesuffix("/").removesuffix(".git")
    match = re.fullmatch(
        r"(?:https://github\.com/)?([a-z0-9-]+/[a-z0-9_.-]+)", value, re.I | re.ASCII
    )
    if not match or match[1].split("/")[1] in {".", ".."}:
        raise ValueError("请输入 owner/repo 或 https://github.com/owner/repo")
    return match[1]


def fetch_runs(repo: str, limit: int) -> list[dict]:
    return _items(_json(repo, "actions/runs", per_page=limit), "workflow_runs")


def _check(response):
    if response.status_code == 404:
        raise RuntimeError("找不到资源，请检查仓库、运行编号和访问权限。")
    if response.status_code in (403, 429):
        raise RuntimeError(f"HTTP {response.status_code}，访问受限或请求过于频繁。")
    if response.status_code != 200:
        raise RuntimeError(f"GitHub 请求失败，HTTP {response.status_code}")


def _json(repo, path, **params):
    url = f"https://api.github.com/repos/{repo}/{path}"
    try:
        response = requests.get(url, params=params, timeout=(5, 20))
    except requests.RequestException as exc:
        raise RuntimeError("连接 GitHub 失败，请检查网络或代理设置。") from exc

    _check(response)
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError("GitHub 返回的数据格式异常。") from exc


def _items(data, key):
    items = data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise RuntimeError("GitHub 返回的数据格式异常。")
    return items


def fetch_jobs(repo, run_id, attempt):
    path = f"actions/runs/{run_id}/attempts/{attempt}/jobs"
    jobs = []
    page = 1
    while True:
        data = _json(repo, path, per_page=100, page=page)
        batch = _items(data, "jobs")
        jobs.extend(batch)
        if len(batch) < 100 or len(jobs) >= data.get("total_count", float("inf")):
            return jobs
        page += 1


def fetch_annotations(repo, job_id):
    data = _json(repo, f"check-runs/{job_id}/annotations", per_page=5)
    return _items({"annotations": data}, "annotations")


def fetch_log(repo, job_id):
    """只保留日志末尾，限制下载量。requests 跨主机重定向时移除认证头。"""
    url = f"https://api.github.com/repos/{repo}/actions/jobs/{job_id}/logs"
    token = os.getenv("AGENTIC_CI_LOG_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    tail = b""
    size = 0
    try:
        with requests.get(url, headers=headers, stream=True, timeout=(5, 20)) as response:
            _check(response)
            for block in response.iter_content(65536):
                size += len(block)
                if size > 16 * 1024 * 1024:
                    raise RuntimeError("日志超过 16 MiB，请在 GitHub 查看。")
                tail = (tail + block)[-65536:]
    except requests.RequestException:
        raise RuntimeError("日志下载中断。") from None
    return tail.decode("utf-8-sig", errors="replace")
