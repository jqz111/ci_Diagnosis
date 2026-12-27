import json
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from app import agent, database as db
from app.diagnosis import diagnose


ROW = dict(id=2, name="tests", result="failure", created="2026-01-01T12:00:00Z",
           attempt=1, seconds=20)
JOB = dict(id=3, name="unit", result="failure", steps=[])
REPORT = {"判断": "检查测试数据", "依据": ["E1"], "修复建议": "核对输入", "验证方法": "单独重跑"}


@pytest.fixture
def post(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("ANTHROPIC_MODEL", "test-model")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "example-only")
    mock = Mock()
    monkeypatch.setattr(agent.requests, "post", mock)
    return mock


def response(data):
    result = Mock(status_code=200)
    result.json.return_value = {"content": [{"type": "text", "text": json.dumps(data)}]}
    return result


def packet():
    return agent.prepare(ROW, JOB, diagnose(JOB), ["token=secretvalue"],
                         [ROW, dict(ROW, id=1, result="success"), dict(ROW, id=3)])


def test_history_lookup(post):
    post.side_effect = [response({"查询": "历史"}), response(dict(REPORT, 依据=["E1", "H1"]))]
    data = packet()
    assert data["H1"] == ["success"]
    assert "secretvalue" not in str(data)
    fields, refs = agent.analyze(data)
    assert fields["判断"] == REPORT["判断"] and "success" in refs["H1"]
    assert post.call_count == 2 and not post.call_args.kwargs["allow_redirects"]
    assert post.call_args.args[0] == "https://example.invalid/v1/messages"


@pytest.mark.parametrize("invalid", [{"查询": "历史"}, dict(REPORT, 依据=["E99"]), {},
                                     dict(REPORT, 依据=["H1"])])
def test_reject_unverified(post, invalid):
    post.return_value = response(invalid)
    with pytest.raises(RuntimeError):
        agent.analyze(packet())
    assert post.call_count <= 2


def test_dashboard_explicit_only(post, monkeypatch):
    monkeypatch.setattr(db, "repositories", lambda: ["a/b"])
    monkeypatch.setattr(db, "history", lambda repo: [ROW])
    monkeypatch.setattr(db, "load_jobs", lambda *args: [JOB])
    app = AppTest.from_file("dashboard.py", default_timeout=15).run()
    assert not app.exception
    post.assert_not_called()
    post.return_value = response(REPORT)
    next(b for b in app.button if b.label == "发送证据并生成报告").click().run()
    assert any(t.value == REPORT["判断"] for t in app.text)
    app.text_area[0].input("new error").run()
    assert not any(t.value == REPORT["判断"] for t in app.text)
    assert not app.exception and post.call_count == 1
