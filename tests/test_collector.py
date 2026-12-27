import sqlite3
from unittest.mock import Mock

import pytest
import requests

from app.collector import collect, report
from app.database import save_runs
from app.github_client import parse_repo, fetch_runs


RUN = dict(id=12, name="Lint", status="completed", conclusion="failure",
           created_at="2026-01-01T00:00:00Z", run_started_at="2026-01-01T00:01:00Z",
           updated_at="2026-01-01T00:02:05Z")


def test_repo():
    assert parse_repo("https://github.com/psf/requests.git/") == "psf/requests"
    assert parse_repo("psf/requests") == "psf/requests"


@pytest.mark.parametrize("value", ["https://other.com/a/b", "a/b/actions", "a/..", "a"])
def test_invalid_repo(value):
    with pytest.raises(ValueError):
        parse_repo(value)


def test_summary():
    rows = collect([RUN, dict(RUN, conclusion="success"), dict(RUN, conclusion="cancelled"),
                    dict(RUN, status="queued", conclusion=None)])
    assert rows[0]["seconds"] == 65
    assert rows[-1]["seconds"] is None
    result = report("a/b", rows)
    assert "成功 1  失败 1  取消 1  其他或未完成 1" in result
    assert "/runs/12/attempts/1" in result
    assert "暂无" in report("a/b", [])


def test_save(tmp_path):
    path = tmp_path / "ci.sqlite3"
    save_runs("A/B", collect([dict(RUN, status="queued", conclusion=None)]), path)
    save_runs("a/b", collect([RUN, dict(RUN, run_attempt=2, conclusion="success")]), path)
    db = sqlite3.connect(path)
    assert db.execute("SELECT attempt, result FROM runs ORDER BY attempt").fetchall() == [
        (1, "failure"), (2, "success")]
    db.close()


def test_fetch(monkeypatch):
    get = Mock()
    monkeypatch.setattr(requests, "get", get)
    get.return_value.status_code = 200
    get.return_value.json.return_value = {"workflow_runs": [RUN]}
    assert fetch_runs("a/b", 20) == [RUN]
    assert get.call_args.kwargs["params"] == {"per_page": 20}
    get.return_value.status_code = 404
    with pytest.raises(RuntimeError, match="找不到"):
        fetch_runs("a/b", 20)
    get.side_effect = requests.Timeout()
    with pytest.raises(RuntimeError, match="连接"):
        fetch_runs("a/b", 20)
