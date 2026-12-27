import json
import sqlite3
from contextlib import closing
from pathlib import Path


DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "ci.sqlite3"


def save_jobs(repo, run_id, attempt, jobs, path=DEFAULT_DB):
    """每次尝试保存一份任务快照，不保存原始日志。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS job_snapshots (
                repo TEXT COLLATE NOCASE, run_id INTEGER, attempt INTEGER,
                jobs TEXT NOT NULL, PRIMARY KEY (repo, run_id, attempt)
            )
        """)
        db.execute("INSERT OR REPLACE INTO job_snapshots VALUES (?, ?, ?, ?)",
                   (repo, run_id, attempt, json.dumps(jobs, ensure_ascii=False)))


def save_runs(repo: str, rows: list[dict], path: Path = DEFAULT_DB) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                repo TEXT COLLATE NOCASE, id INTEGER, attempt INTEGER,
                name TEXT, result TEXT, seconds INTEGER, created TEXT,
                PRIMARY KEY (repo, id, attempt)
            )
        """)
        # 同一次尝试可以从 queued 变成 success，重新运行则保留新的一条记录。
        db.executemany("""
            INSERT INTO runs (repo, id, attempt, name, result, seconds, created)
            VALUES (:repo, :id, :attempt, :name, :result, :seconds, :created)
            ON CONFLICT(repo, id, attempt) DO UPDATE SET
                result = excluded.result, seconds = excluded.seconds, name = excluded.name
        """, (dict(row, repo=repo) for row in rows))
