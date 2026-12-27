"""从项目根目录运行 python -m streamlit run dashboard.py。"""
from html import escape
import sqlite3

import altair as alt
import streamlit as st

from app import database as db
from app.analytics import FAILED, distribution, summary, trend
from app.collector import collect
from app.github_client import fetch_runs, parse_repo
from app.inspect_run import refresh_jobs, evidence
from app.diagnosis import diagnose

st.set_page_config(page_title="Agentic CI · 运行分析", page_icon="🔎", layout="wide")
st.html("""<style>
.stMainBlockContainer {max-width:1440px;padding-top:3.5rem;padding-bottom:3rem}
.brand {font:700 24px 'Segoe UI',sans-serif;letter-spacing:-.6px}
.brand span {color:#67c8ff;margin-right:10px}
.brand small {font-size:15px;color:#9db1ca;margin-left:16px;font-weight:400}
.pipeline {display:flex;gap:3px;margin:0 0 8px;height:14px}
.pipeline i {flex:1;border-radius:2px;background:#62748b}
.pipeline i.ok {background:#47d4b0}
.pipeline i.fail {background:#ff808c}
.step {display:flex;align-items:baseline;gap:10px;padding:7px 0;font-size:14px;
       overflow-wrap:anywhere;border-bottom:1px solid #23324a}
.step b {flex:none;font-size:12px}
div[data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;font-weight:600}
</style>""")


def elapsed(seconds):
    return "—" if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"


def status(result):
    if result in FAILED:
        return "fail", "#ff808c", "失败"
    if result == "success":
        return "ok", "#47d4b0", "成功"
    return "", "#9db1ca", {"cancelled": "取消", "skipped": "跳过",
                           "in_progress": "执行中", "queued": "排队中"}.get(result, result)


def overview(rows):
    stats = summary(rows)
    with st.container(border=True):
        a, b, c, d = st.columns(4)
        a.metric("运行次数", len(rows))
        b.metric("成功率", "—" if stats["rate"] is None else f"{stats['rate']:.1%}",
                 help="成功次数 ÷（成功 + 失败）。超时和启动失败计入失败。")
        c.metric("失败次数", stats["failed"])
        d.metric("平均耗时 · 分:秒", elapsed(stats["average"]), help="只统计有耗时估算的运行。")
        segments = []
        for r in reversed(rows):
            kind, _, label = status(r["result"])
            title = escape(f"{r['name']} · {label} · {r['created']}")
            segments.append(f'<i class="{kind}" title="{title}"></i>')
        st.html('<div class="pipeline">' + "".join(segments) + "</div>")
        st.caption(f"从早到晚　 :green[成功 {stats['success']}]　 :red[失败 {stats['failed']}]　"
                   f"其他 {len(rows) - stats['success'] - stats['failed']}")

    left, right = st.columns([3, 2])
    with left.container(border=True):
        st.markdown("**成功率趋势**　:grey[每点最多统计最近 10 次明确结果]")
        points = trend(rows)
        if points:
            line = alt.Chart(alt.Data(values=points)).mark_line(
                color="#67c8ff", strokeWidth=3, point=len(points) < 60
            ).encode(
                x=alt.X("序号:Q", title=None, axis=alt.Axis(tickMinStep=1)),
                y=alt.Y("成功率:Q", title=None, scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format=".0%", tickCount=5)),
                tooltip=["工作流:N", "时间:N", "样本:Q", alt.Tooltip("成功率:Q", format=".1%")])
            st.altair_chart(line.properties(height=175), width="stretch")
        else:
            st.info("暂无成功或失败结果。")
    with right.container(border=True):
        st.markdown("**耗时分布**　:grey[运行次数]")
        bars = alt.Chart(alt.Data(values=distribution(rows))).mark_bar(
            color="#47d4b0", cornerRadiusTopLeft=4, cornerRadiusTopRight=4
        ).encode(x=alt.X("耗时:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
                 y=alt.Y("次数:Q", title=None, axis=alt.Axis(tickMinStep=1)),
                 tooltip=["耗时:N", "次数:Q"])
        st.altair_chart(bars.properties(height=175), width="stretch")


def diagnosis_panel(repo, job):
    key = f"diagnosis:{repo}:{job['id']}"
    if st.button("读取日志并分类", key=key, width="stretch"):
        output = []
        with st.spinner("正在查询失败任务…"):
            log, annotations = evidence(repo, job["id"], output.append)
        st.session_state[key + ":result"] = (diagnose(job, log, annotations), output)
    cached = st.session_state.get(key + ":result")
    result = cached[0] if cached else diagnose(job)
    with st.expander("粘贴日志片段进行本地分析"):
        pasted = st.text_area("请先移除敏感信息，清空后恢复 GitHub 结果",
                              max_chars=65536, key=key + ":paste")
    if pasted.strip():
        result = diagnose(job, pasted, source="手动输入")
        st.caption("当前使用手动输入的日志片段")
    st.markdown(f"**规则分类 · {result.category}**")
    st.caption(result.source)
    st.code(result.evidence, language=None, wrap_lines=True)
    st.write(result.advice)
    if cached and not pasted.strip():
        with st.expander("查看日志摘录与读取状态", expanded=result.category == "证据不足"):
            st.code("\n".join(cached[1]), language=None, wrap_lines=True)


def details(repo, row):
    args = repo, row["id"], row["attempt"]
    st.markdown("**任务与步骤**")
    st.text(row["name"])
    st.caption(f"#{row['id']} · 第 {row['attempt']} 次尝试 · {row['result']}")
    jobs = db.load_jobs(*args)
    update, link = st.columns(2)
    link.link_button("打开 GitHub", f"https://github.com/{repo}/actions/runs/"
                     f"{row['id']}/attempts/{row['attempt']}", width="stretch")
    if update.button("获取任务" if jobs is None else "刷新任务", width="stretch"):
        try:
            jobs = refresh_jobs(*args)
        except RuntimeError as exc:
            st.warning(str(exc))
    if jobs is None:
        st.caption("点击「获取任务」从 GitHub 读取这次运行的步骤。")
        return
    if not jobs:
        st.info("这次运行暂无任务。")
    for job in sorted(jobs, key=lambda j: j["result"] not in FAILED):
        with st.expander(f"{status(job['result'])[2]} · {job['name']}",
                         expanded=job["result"] in FAILED or len(jobs) == 1):
            if job["result"] in FAILED:
                diagnosis_panel(repo, job)
            if not job["steps"]:
                st.caption("GitHub 未返回步骤。")
            for step in job["steps"]:
                _, color, label = status(step["result"])
                st.html(f'<div class="step"><b style="color:{color}">{step["number"]} '
                        f'{escape(label)}</b>{escape(step["name"])}</div>')


def dashboard():
    brand, picker, sync = st.columns([4, 4, 1.6], vertical_alignment="center")
    brand.html('<div class="brand"><span>⑂</span>Agentic CI<small>运行分析</small></div>')
    repo = picker.selectbox("选择或输入仓库", db.repositories() or ["psf/requests"],
                            accept_new_options=True, label_visibility="collapsed",
                            placeholder="输入 owner/repo 或 GitHub 地址")
    clicked = sync.button("同步最新 50 次", type="primary", width="stretch")
    if not repo:
        st.info("请选择或输入一个公开仓库。")
        return
    repo = parse_repo(repo)
    if clicked:
        try:
            with st.spinner("正在读取 GitHub Actions…"):
                fresh = collect(fetch_runs(repo, 50))
                if fresh:
                    db.save_runs(repo, fresh)
                    st.toast(f"已同步 {len(fresh)} 次运行")
                else:
                    st.warning("GitHub 未返回运行记录，已有的本地数据会保留。")
        except RuntimeError as exc:
            st.warning(str(exc))
    rows = db.history(repo)
    if not rows:
        st.info("暂无本地数据。点击「同步最新 50 次」获取公开仓库的运行记录。")
        return
    flow, limit, info = st.columns([3, 2, 4], vertical_alignment="center")
    selected = flow.selectbox("工作流", [None] + sorted({r["name"] for r in rows}),
                              format_func=lambda v: v or "全部工作流", label_visibility="collapsed")
    count = limit.selectbox("范围", [20, 50, 100, 500], format_func=lambda n: f"最近 {n} 次",
                            label_visibility="collapsed")
    rows = [r for r in rows if selected is None or r["name"] == selected][:count]
    if not rows:
        st.info("请重新选择工作流。")
        return
    info.caption(f"本地记录　{rows[-1]['created'][:10]} 至 {rows[0]['created'][:10]} · UTC")
    overview(rows)
    history, detail = st.columns([3, 2])
    with history.container(border=True):
        st.markdown("**运行记录**　:grey[选择一行查看任务]")
        failed_only = st.checkbox("只看失败记录")
        visible = [r for r in rows if not failed_only or r["result"] in FAILED]
        if not visible:
            st.info("当前范围内没有失败记录。")
            return
        table = [{"状态": status(r["result"])[2], "工作流": r["name"],
                  "耗时": elapsed(r["seconds"]), "创建时间 (UTC)": r["created"][5:16].replace("T", " "),
                  "尝试": r["attempt"]} for r in visible]
        event = st.dataframe(table, hide_index=True, on_select="rerun", selection_mode="single-row",
                             width="stretch", height=min(420, 39 + len(table) * 35))
        default = next((r for r in visible if r["result"] in FAILED), visible[0])
        chosen = visible[event.selection.rows[0]] if event.selection.rows else default
    with detail.container(border=True):
        details(repo, chosen)


try:
    dashboard()
except (ValueError, sqlite3.Error, OSError) as exc:
    st.error(str(exc))
