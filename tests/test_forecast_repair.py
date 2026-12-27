import sqlite3
import subprocess

import pytest

from app import database as db, repair
from app.forecast import example, forecasts


def test_forecast_windows_and_groups():
    high, low = forecasts(list(example())[::-1])
    assert high["risk"] == pytest.approx(6.5 / 31)
    assert low["risk"] == pytest.approx(2.5 / 31)
    assert high["backtests"] == 26 and 0 < high["brier"] < 1


def test_insufficient_and_excluded():
    rows = list(example())[:9]
    base = rows[-1]
    rows += [dict(base, attempt=2), dict(base, result="cancelled"), dict(base, finished=None)]
    item, = forecasts(rows)
    assert item["risk"] is None and item["count"] == 9


def test_overlap_excluded_from_backtest():
    rows = list(example())[:11]
    rows[9]["finished"] = rows[10]["created"]
    assert forecasts(rows)[0]["backtests"] == 0
    rows.append(list(example())[11])
    item = forecasts(rows)[0]
    assert item["backtests"] == 1
    assert item["brier"] == pytest.approx((1 - 1.5 / 12) ** 2)


def test_migrate_database(tmp_path):
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE runs(repo TEXT,id INTEGER,attempt INTEGER,name TEXT,"
                       "result TEXT,seconds INTEGER,created TEXT,PRIMARY KEY(repo,id,attempt))")
    connection.execute("INSERT INTO runs VALUES('a/b',99,1,'old','success',20,'2020')")
    connection.commit()
    connection.close()
    db.save_runs("a/b", [dict(next(example()), seconds=180)], path)
    rows = db.history("a/b", path)
    assert rows[0]["finished"] and rows[1]["finished"] is None


@pytest.mark.parametrize("source", [b"x=1", b"x=1\r\n", b"raise Exception('not executed')\n"])
def test_git_apply(tmp_path, source):
    file = tmp_path / "demo.py"
    file.write_bytes(source)
    fixed, patch = repair.repair(file.name, source)
    assert patch and file.read_bytes() == source
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "-"],
                   input=patch.encode(), cwd=tmp_path, check=True)
    assert file.read_bytes() == fixed
    assert repair.repair(file.name, fixed) == (fixed, "")


@pytest.mark.parametrize("path,data", [("../test.py", b"a=1"), ("a.py", b"def :"),
                                        ("a.py", b"x" * 262145), ("a.py", b"")],
                         ids=["path", "syntax", "size", "empty"])
def test_invalid_input(path, data):
    with pytest.raises(ValueError):
        repair.repair(path, data)


def test_block_changed_semantics(monkeypatch):
    monkeypatch.setattr(repair, "format_once", lambda content: b"x = 2\n")
    with pytest.raises(ValueError, match="语法树"):
        repair.repair("src/example.py", b"x=1")
