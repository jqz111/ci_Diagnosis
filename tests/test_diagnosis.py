import pytest
from streamlit.testing.v1 import AppTest

from app import database as db, github_client as github
from app.diagnosis import diagnose


JOB = {"id": 42, "name": "lint", "result": "failure", "steps": [
    {"number": 4, "name": "Run pre-commit", "result": "failure"}]}


@pytest.mark.parametrize("message,category", [
    ("ModuleNotFoundError: No module named 'yaml'\n1 failed in 1s", "依赖问题"),
    ("bash: my-tool: command not found", "环境异常"),
    ("fatal: Could not resolve host: github.com", "网络异常"),
    ("src/main.cpp:31:4: error: expected ';'", "编译错误"),
    ("error TS2304: Cannot find name 'foo'", "编译错误"),
    ("- files were modified by this hook", "代码规范检查失败"),
    ("TimeoutError: timed out after 30s", "执行超时"),
    ("FAILED tests/test_ci.py::test_sync - AssertionError", "测试失败"),
    ("Process completed with exit code 1.", "证据不足"),
    ("0 failed, 21 passed", "证据不足"),
    ("Build step 1 failed in 2s", "证据不足"),
    ("======= 1 failed, 4 passed in 2s =======", "测试失败"),
])
def test_category(message, category):
    assert diagnose(JOB, message).category == category


def test_status_and_location():
    result = diagnose(JOB)
    assert result.category == "证据不足" and "Run pre-commit" in result.evidence
    assert diagnose(dict(JOB, result="timed_out")).category == "执行超时"
    assert diagnose(dict(JOB, result="startup_failure")).category == "启动失败"
    result = diagnose(JOB, annotations=["line one\nSyntaxError: unexpected indent"])
    assert result.source == "检查注释" and result.evidence.startswith("SyntaxError")


def test_dashboard_diagnosis(monkeypatch):
    monkeypatch.setattr(db, "repositories", lambda: ["a/b"])
    monkeypatch.setattr(db, "history", lambda repo: [
        dict(id=1, attempt=1, result="failure", name="lint", created="2026-01-01T12:00:00Z",
             seconds=12)])
    monkeypatch.setattr(db, "load_jobs", lambda *args: [JOB])

    def forbidden(*args):
        raise RuntimeError("HTTP 403")

    monkeypatch.setattr(github, "fetch_log", forbidden)
    monkeypatch.setattr(github, "fetch_annotations", lambda *args: [{"message": "error TS1234: x"}])
    app = AppTest.from_file("dashboard.py", default_timeout=15).run()
    assert any("证据不足" in item.value for item in app.markdown)
    next(b for b in app.button if b.label == "读取日志并分类").click().run()
    assert any("编译错误" in item.value for item in app.markdown)
    app.text_area[0].input("AssertionError: bad value").run()
    assert any("测试失败" in item.value for item in app.markdown)
    app.text_area[0].input("").run()
    assert any("编译错误" in item.value for item in app.markdown)
    assert not app.exception
