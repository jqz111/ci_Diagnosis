import json
import sqlite3
from contextlib import closing
from pathlib import Path


DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "ci.sqlite3"


def read_rows(table, query, params=(), path=DEFAULT_DB):
    if not path.exists():
        return []
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                          (table,)).fetchone():
            return []
        return [dict(row) for row in db.execute(query, params)]


def repositories(path=DEFAULT_DB):
    return [r["repo"] for r in read_rows(
        "runs", "SELECT repo FROM runs GROUP BY repo ORDER BY MAX(created) DESC", path=path)]


def history(repo, path=DEFAULT_DB):
    return read_rows("runs", """
        SELECT * FROM runs WHERE repo=?
        ORDER BY created DESC, id DESC, attempt DESC LIMIT 500
    """, (repo,), path)


def load_jobs(repo, run_id, attempt, path=DEFAULT_DB):
    rows = read_rows("job_snapshots", """
        SELECT jobs FROM job_snapshots WHERE repo=? AND run_id=? AND attempt=?
    """, (repo, run_id, attempt), path)
    return json.loads(rows[0]["jobs"]) if rows else None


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
        if "finished" not in {col[1] for col in db.execute("PRAGMA table_info(runs)")}:
            db.execute("ALTER TABLE runs ADD COLUMN finished TEXT")
        # 同一次尝试可以从 queued 变成 success，重新运行则保留新的一条记录。
        db.executemany("""
            INSERT INTO runs (repo, id, attempt, name, result, seconds, created, finished)
            VALUES (:repo, :id, :attempt, :name, :result, :seconds, :created, :finished)
            ON CONFLICT(repo, id, attempt) DO UPDATE SET
                result = excluded.result, seconds = excluded.seconds, name = excluded.name,
                finished = excluded.finished
        """, (dict(row, repo=repo, finished=row.get("finished")) for row in rows))
