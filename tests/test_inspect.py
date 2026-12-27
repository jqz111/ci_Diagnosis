import json
import sqlite3
from unittest.mock import MagicMock, Mock

import pytest

from app import github_client as github
from app import inspect_run as inspector
from app.database import save_jobs


def test_jobs_paginate_same_attempt(monkeypatch):
    pages = Mock(side_effect=[
        {"total_count": 101, "jobs": [{"id": i} for i in range(100)]},
        {"total_count": 101, "jobs": [{"id": 100}]},
    ])
    monkeypatch.setattr(github, "_json", pages)
    assert len(github.fetch_jobs("a/b", 12, 2)) == 101
    pages.assert_called_with("a/b", "actions/runs/12/attempts/2/jobs", per_page=100, page=2)


def test_snapshot(tmp_path):
    path = tmp_path / "test.db"
    save_jobs("a/b", 1, 1, [], path)
    save_jobs("A/B", 1, 1, [{"name": "测试"}], path)
    save_jobs("a/b", 1, 2, [], path)
    db = sqlite3.connect(path)
    rows = db.execute("SELECT jobs FROM job_snapshots ORDER BY attempt").fetchall()
    db.close()
    assert [json.loads(r[0]) for r in rows] == [[{"name": "测试"}], []]


@pytest.mark.parametrize("logs", [True, False])
def test_inspect(monkeypatch, capsys, logs):
    jobs = [{"id": 10, "name": "test", "conclusion": "success"},
            {"id": 11, "name": "lint", "conclusion": "failure", "steps": [
                {"number": 4, "name": "Run pre-commit", "conclusion": "failure"}]}]
    monkeypatch.setattr(github, "fetch_jobs", Mock(return_value=jobs))
    monkeypatch.setattr(inspector, "save_jobs", Mock())
    fetch = Mock(side_effect=RuntimeError("HTTP 403"))
    monkeypatch.setattr(github, "fetch_log", fetch)
    monkeypatch.setattr(github, "fetch_annotations", Mock(return_value=[{"message": "exit 1"}]))
    inspector.inspect_run("a/b", 1, 1, logs)
    output = capsys.readouterr().out
    assert "Run pre-commit" in output
    if logs:
        fetch.assert_called_once_with("a/b", 11)
        assert "HTTP 403" in output and "exit 1" in output
    else:
        fetch.assert_not_called()


def test_log_tail(monkeypatch, capsys):
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 200
    response.iter_content.return_value = [b"x" * 65536, b"\n\x1b[31mERROR sample\nfinished"]
    monkeypatch.setattr(github.requests, "get", Mock(return_value=response))
    inspector.evidence("a/b", 11)
    output = capsys.readouterr().out
    assert "ERROR sample" in output and "finished" not in output and "\x1b" not in output
