from streamlit.testing.v1 import AppTest

from app import database as db
from app import github_client as github
from app.analytics import distribution, summary, trend


def test_rates_and_bins():
    rows = [{"result": state, "seconds": sec, "name": "demo", "created": "now"}
            for state, sec in zip(["success", "timed_out", "cancelled", "queued", "failure"],
                                  [0, 30, 60, None, 300])]
    assert summary(rows)["rate"] == 1 / 3
    assert summary(rows[2:4])["rate"] is None
    assert [r["次数"] for r in distribution(rows)] == [1, 1, 1, 0, 1]
    points = trend([rows[0]] * 10 + [rows[-1]])
    assert points[0]["成功率"] == 0
    assert points[-1]["成功率"] == 1


def test_database(tmp_path):
    path = tmp_path / "dashboard.db"
    assert db.repositories(path) == []
    row = dict(id=1, attempt=1, name="lint", result="failure", seconds=20, created="now")
    db.save_runs("a/b", [row, dict(row, attempt=2)], path)
    assert db.repositories(path) == ["a/b"]
    assert db.history("A/B", path)[0]["attempt"] == 2
    assert db.load_jobs("a/b", 1, 1, path) is None
    db.save_jobs("a/b", 1, 1, [{"name": "lint"}], path)
    assert db.load_jobs("a/b", 1, 1, path)[0]["name"] == "lint"
    assert db.load_jobs("a/b", 1, 2, path) is None


def test_dashboard(monkeypatch):
    rows = []
    monkeypatch.setattr(db, "repositories", lambda: ["a/b"])
    monkeypatch.setattr(db, "history", lambda repo: rows)
    monkeypatch.setattr(db, "load_jobs", lambda *args: None)
    monkeypatch.setattr(db, "save_runs", lambda repo, data: rows.extend(data))
    app = AppTest.from_file("dashboard.py", default_timeout=15).run()
    assert app.info and not app.exception

    def offline(*args):
        raise RuntimeError("offline")

    monkeypatch.setattr(github, "fetch_runs", offline)
    app.button[0].click().run()
    assert app.warning[0].value == "offline"
    run = dict(id=1, name="lint", created_at="2026-12-01T12:00:00Z",
               status="completed", conclusion="failure")
    monkeypatch.setattr(github, "fetch_runs", lambda *args: [
        run, dict(run, id=2, name="tests", conclusion="success")])
    app.button[0].click().run()
    assert app.metric[1].value == "50.0%"
    app.checkbox[0].check().run()
    assert len(app.dataframe[0].value) == 1
    app.selectbox[1].select("tests").run()
    assert app.metric[1].value == "100.0%"
    assert app.info and not app.exception
