"""从项目根目录运行 python -m streamlit run dashboard.py。"""
from html import escape
import sqlite3
from urllib.parse import urlsplit

import altair as alt
import streamlit as st

from app import database as db
from app import agent
from app.forecast import forecasts, example, MINIMUM
from app.repair import repair
from app.analytics import FAILED, distribution, summary, trend
from app.collector import collect
from app.github_client import fetch_runs, parse_repo
from app.inspect_run import refresh_jobs, evidence
from app.diagnosis import diagnose

st.set_page_config(page_title="Agentic CI · 运行分析", page_icon="🔎", layout="wide")
st.html("""<style>
.stMain,.stAppHeader {background:#f4f7fc}
.stMainBlockContainer {max-width:1440px;padding:4rem 4% 3rem}
.stMain {font-family:"Segoe UI","Microsoft YaHei",sans-serif;color:#172943}
.stMain [data-testid="stVerticalBlockBorderWrapper"] {background:white}
.stMain [data-testid="stVerticalBlock"][class*="st-key-panel"] {
  background:white;border:1px solid #d7e1ef;border-radius:16px;padding:20px}
.brand {display:flex;align-items:center;gap:10px;font:700 24px 'Segoe UI',sans-serif}
.brand i {display:flex;align-items:center;justify-content:center;gap:3px;
          width:36px;height:36px;background:#2456cf;border-radius:10px}
.brand i b {width:4px;height:12px;background:white;border-radius:2px}
.brand i b:nth-child(2) {height:22px}
.brand i b:last-child {height:16px}
.brand small {font-size:15px;color:#425977;border-left:1px solid #c6d3e5;padding-left:12px;font-weight:500}
.pipeline {display:flex;gap:min(3px,0.15%);height:13px}
.pipeline i {flex:1;min-width:0;border-radius:2px;background:#8796ad}
.pipeline i.ok {background:#149778}
.pipeline i.fail {background:#d4394a;transform:scaleY(1.4)}
.step {display:flex;align-items:baseline;gap:10px;padding:9px 6px;font-size:14px;
       overflow-wrap:anywhere;border-bottom:1px solid #e3eaf3}
.step.fail {background:#fff0f0;border-left:3px solid #cc3045;color:#992138}
.step b {flex:none;font-size:13px}
.stMain [data-testid="stCaptionContainer"],
.stMain [data-testid="stCaptionContainer"] p {color:#435774!important;opacity:1!important}
.legend {display:flex;flex-wrap:wrap;gap:16px;color:#435774;font-size:14px}
.legend .good {color:#076d55}
.legend .bad {color:#b11e38}
.stMain [data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;font-weight:650}
.st-key-panelSummary [data-testid="stColumn"]:nth-child(2) [data-testid="stMetricValue"] {color:#087658}
.st-key-panelSummary [data-testid="stColumn"]:nth-child(3) [data-testid="stMetricValue"] {color:#bc2941}
@media(max-width:640px){
 .stMainBlockContainer {padding-inline:14px}
 .st-key-panelSummary [data-testid="stColumn"] {min-width:42%;width:42%;flex:1 1 42%}
 .stMain [data-testid="stVerticalBlock"][class*="st-key-panel"] {padding:13px}
}
</style>""")


def elapsed(seconds):
    return "—" if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"


def status(result):
    if result in FAILED:
        return "fail", "#b11e38", "失败"
    if result == "success":
        return "ok", "#076d55", "成功"
    return "", "#495e79", {"cancelled": "取消", "skipped": "跳过",
                           "in_progress": "执行中", "queued": "排队中"}.get(result, result)


def chart(plot):
    styled = (plot.properties(height=175, background="transparent")
              .configure_axis(labelColor="#415771", labelFontSize=12,
                              gridColor="#e5ecf5", domain=False, ticks=False, labelPadding=8)
              .configure_view(stroke=None))
    st.altair_chart(styled, width="stretch", theme=None)


def overview(rows):
    stats = summary(rows)
    with st.container(key="panelSummary"):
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
        st.html(f"""<div class="legend">从早到晚
            <span class="good">成功 {stats['success']}</span>
            <span class="bad">失败 {stats['failed']}</span>
            <span>其他 {len(rows) - stats['success'] - stats['failed']}</span></div>""")

    left, right = st.columns([3, 2])
    with left.container(key="panelTrend"):
        st.markdown("**成功率趋势**　最近 10 次滚动统计")
        points = trend(rows)
        if points:
            line = alt.Chart(alt.Data(values=points)).mark_line(
                color="#2456cf", strokeWidth=3, point=len(points) < 60
            ).encode(
                x=alt.X("序号:Q", title=None, axis=alt.Axis(tickMinStep=1, grid=False)),
                y=alt.Y("成功率:Q", title=None, scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format=".0%", tickCount=5)),
                tooltip=["工作流:N", "时间:N", "样本:Q", alt.Tooltip("成功率:Q", format=".1%")])
            chart(line)
        else:
            st.info("暂无成功或失败结果。")
    with right.container(key="panelTiming"):
        st.markdown("**耗时分布**　运行次数")
        bars = alt.Chart(alt.Data(values=distribution(rows))).mark_bar(
            color="#12826f", cornerRadiusTopLeft=5, cornerRadiusTopRight=5
        ).encode(x=alt.X("耗时:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
                 y=alt.Y("次数:Q", title=None, axis=alt.Axis(tickMinStep=1)),
                 tooltip=["耗时:N", "次数:Q"])
        chart(bars)


def ai_panel(repo, row, job, result, excerpt, key):
    st.markdown("**AI 诊断助手**")
    try:
        url, model = agent.settings()
    except ValueError as exc:
        st.caption(str(exc))
        return
    packet = agent.prepare(row, job, result, excerpt, db.history(repo))
    st.caption(f"{model} · {urlsplit(url).hostname} · 最多 2 次请求，可能产生费用")
    with st.expander("预览将发送的证据"):
        st.json(packet)
        st.caption("H1 仅在模型请求历史时发送。请检查是否仍有敏感信息。")
    cache = key + ":report"
    if st.button("发送证据并生成报告", key=key + ":ask", type="primary", width="stretch"):
        try:
            with st.spinner("正在分析失败证据…"):
                st.session_state[cache] = (packet, agent.analyze(packet))
        except RuntimeError as exc:
            st.warning(str(exc))
    if cache in st.session_state and st.session_state[cache][0] == packet:
        fields, refs = st.session_state[cache][1]
        for label, value in fields.items():
            st.markdown(f"**{label}**")
            st.text(value)
        with st.expander("核对报告依据"):
            for ref, value in refs.items():
                st.text(f"{ref}  {value}")


def diagnosis_panel(repo, row, job):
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
    excerpt = pasted.splitlines() if pasted.strip() else (cached[1] if cached else [])
    ai_panel(repo, row, job, result, excerpt, key)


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
                diagnosis_panel(repo, row, job)
            if not job["steps"]:
                st.caption("GitHub 未返回步骤。")
            for step in job["steps"]:
                kind, color, label = status(step["result"])
                st.html(f'<div class="step {kind}"><b style="color:{color}">{step["number"]} '
                        f'{escape(label)}</b>{escape(step["name"])}</div>')


def prediction_view(repo):
    with st.container(key="panelForecast"):
        st.markdown("### 下一次运行的失败风险")
        st.caption("按工作流统计最近 30 次有明确结果的首次尝试，排除取消、重跑和缺少结束时间的记录。")
        demo = st.toggle("查看独立演示样本", value=False)
        if demo:
            st.warning("以下为合成数据，仅展示计算方式，与当前仓库无关。")
            rows = list(example())
        else:
            if st.button("同步最近 100 次用于预测"):
                try:
                    db.save_runs(repo, collect(fetch_runs(repo, 100)))
                except RuntimeError as exc:
                    st.warning(str(exc))
            rows = db.history(repo)
        predictions = forecasts(rows)
        if not predictions or any(r["risk"] is None for r in predictions):
            st.info(f"每个工作流至少需要 {MINIMUM} 次有效记录。同步可补齐旧记录缺少的结束时间。")
        for item in predictions:
            name, bar, score = st.columns([3, 4, 2], vertical_alignment="center")
            name.text(item["name"])
            n, risk = item["count"], item["risk"]
            if risk is None:
                bar.caption(f"有效记录 {n} / {MINIMUM}，样本不足")
                score.caption("暂无预测")
                continue
            bar.progress(risk, text=f"预计失败 {risk:.1%}　·　最近 {n} 次中失败 {item['failed']} 次")
            score.caption(f"回测 {item['backtests']} 次　Brier {item['brier']:.3f}"
                          if item["backtests"] else "尚无可回测记录")
        with st.expander("如何解读概率和回测分数"):
            st.write("估算值为（失败数 + 0.5）÷（样本数 + 1）。它反映近期历史，不分析代码变更。"
                     "回测时只用目标运行创建前已经结束的记录。Brier 分数是概率和实际结果的平均平方差，"
                     "取值 0 到 1，越低越好。")


def repair_view():
    with st.container(key="panelRepair"):
        st.markdown("### Python 格式自动修复")
        st.write("适用于格式检查失败。仅在本机处理输入文件，不执行源码，也不会修改仓库。")
        upload = st.file_uploader("上传 UTF-8 Python 文件，最大 256 KiB", type=["py"])
        path = st.text_input("仓库内的文件路径", value=upload.name if upload else "example.py")
        source = (upload.getvalue() if upload else
                  st.text_area("或粘贴源码，可直接使用下面的示例", "def add(a,b):\n    return a+b\n",
                               height=140, max_chars=262144).encode())
        if st.button("自动修复并验证", type="primary"):
            try:
                with st.spinner("正在格式化并核对语法树…"):
                    fixed, patch = repair(path, source)
                st.session_state["fix"] = (path, source, fixed, patch)
            except ValueError as exc:
                st.session_state.pop("fix", None)
                st.error(str(exc))
        result = st.session_state.get("fix")
        if not result or result[:2] != (path, source):
            return
        fixed, patch = result[2:]
        if not patch:
            st.success("当前文件已符合 Ruff 默认格式，无需修复。")
            return
        st.success("语法检查通过，修复前后语法树一致，二次格式化无变化。")
        st.code(patch, language="diff")
        file, diff = st.columns(2)
        file.download_button("下载修复后的文件", fixed, file_name=path.split("/")[-1],
                             on_click="ignore", width="stretch")
        diff.download_button("下载 Git 补丁", patch.encode(), file_name="format.patch",
                             on_click="ignore", width="stretch")
        st.caption("请先核对差异。上述检查不包含仓库测试，项目自定义格式规则可能不同。")


def dashboard():
    brand, picker, sync = st.columns([4, 4, 1.6], vertical_alignment="center")
    brand.html("""<div class="brand"><i aria-hidden="true"><b></b><b></b><b></b></i>
                  Agentic CI<small>运行分析</small></div>""")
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
    runs, forecast, fixes = st.tabs(["运行分析", "失败预测", "自动修复"])
    with runs:
        runs_view(repo)
    with forecast:
        prediction_view(repo)
    with fixes:
        repair_view()


def runs_view(repo):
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
    with history.container(key="panelHistory"):
        st.markdown("**运行记录**　选择一行查看任务")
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
    with detail.container(key="panelDetails"):
        details(repo, chosen)


try:
    dashboard()
except (ValueError, sqlite3.Error, OSError) as exc:
    st.error(str(exc))
