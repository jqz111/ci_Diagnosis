import argparse
import sqlite3
import sys

from .collector import collect, report
from .database import save_runs
from .github_client import fetch_runs, parse_repo
from .inspect_run import inspect_run


def main() -> int:
    # Windows 重定向输出时，默认编码可能不支持工作流名称里的 emoji。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="查看公开仓库最近的 GitHub Actions 运行")
    parser.add_argument("repository", nargs="?", help="GitHub 仓库地址或 owner/repo")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--limit", type=int, default=20, help="获取条数，默认 20")
    mode.add_argument("--run", type=int, help="查看指定运行 ID 的任务和步骤")
    parser.add_argument("--attempt", type=int, help="指定重跑次数编号，默认 1")
    parser.add_argument("--logs", action="store_true", help="尝试读取失败任务的日志")
    args = parser.parse_args()
    if args.run is None and (args.logs or args.attempt is not None):
        parser.error("--logs 和 --attempt 需要配合 --run 使用")
    if any(n is not None and n < 1 for n in (args.run, args.attempt)):
        parser.error("运行 ID 和尝试编号必须是正整数")
    if not 1 <= args.limit <= 100:
        parser.error("--limit 必须在 1 到 100 之间")

    try:
        repo = parse_repo(args.repository or input("GitHub 仓库地址 > "))
        if args.run is not None:
            inspect_run(repo, args.run, args.attempt or 1, args.logs)
            return 0
        runs = fetch_runs(repo, args.limit)
        rows = collect(runs)
        print(report(repo, rows))
        if rows:
            save_runs(repo, rows)
            print("已保存到 data/ci.sqlite3")
    except (ValueError, RuntimeError, OSError, sqlite3.Error, EOFError) as exc:
        print(f"操作失败，请检查输入或运行环境。{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
