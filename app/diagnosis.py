"""只使用明确的错误特征做分类，步骤名称仅用于定位。"""
from dataclasses import dataclass
import re

from .analytics import FAILED


@dataclass(frozen=True)
class Diagnosis:
    category: str
    source: str
    evidence: str
    advice: str


# 优先识别具体错误，避免末尾的测试汇总覆盖前面的依赖错误。
RULES = [
    ("依赖问题",
     r"ModuleNotFoundError:|No matching distribution found|Could not find a version that satisfies"
     r"|Cannot find module ['\"]|npm (?:ERR!|error) code (?:ERESOLVE|E404)|ResolutionImpossible",
     "核对缺失包和锁文件，确认安装依赖与执行命令使用同一环境。"),
    ("环境异常",
     r"command not found|is not recognized as an internal|No space left on device"
     r"|Permission denied|EACCES:|not recognized as the name of a cmdlet",
     "核对运行器的工具版本、PATH、目录权限和剩余磁盘空间。"),
    ("网络异常",
     r"Temporary failure in name resolution|Could not resolve host|ECONNRESET"
     r"|Connection refused|Network is unreachable",
     "检查运行器到目标服务的连通性、DNS 和代理设置，再判断是否需要重试。"),
    ("编译错误",
     r"\berror (?:TS|CS|C)\d{3,5}:|SyntaxError:|cannot find symbol|error\[E\d{4}\]"
     r"|\.(?:c|cc|cpp|h|hpp|go|rs|java):\d+(?::\d+)?: (?:fatal )?error:",
     "从第一条编译错误的文件和行号开始，使用 CI 的编译器版本在本地复现。"),
    ("代码规范检查失败",
     r"files were modified by this hook|would reformat |(?:flake8|ruff|black|isort)\.*\s*Failed\b"
     r"|pre-commit hook\(s\) made changes",
     "用仓库配置运行对应检查，审阅格式化差异后再提交。"),
    ("执行超时",
     r"TimeoutError:|timed out after|exceeded the maximum execution time|deadline exceeded",
     "对照步骤耗时和超时上限，检查外部服务等待或阻塞操作。"),
    ("测试失败",
     r"\bAssertionError\b|FAILED\s+\S+::\S+|(?:^|=+ )\s*[1-9]\d* failed(?:,| in |\s*=)"
     r"|Tests run: \d+, Failures: [1-9]|--- FAIL: Test|\bFAIL\s+\S+\.test\.",
     "找到失败用例，单独重跑并对比期望值和实际结果。"),
]


def clean(text):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(text))
    return "".join(c if c.isprintable() else " " for c in text)[:350]


def diagnose(job, log="", annotations=(), source="任务日志"):
    failed = [s for s in job["steps"] if s["result"] in FAILED]
    if job["result"] == "timed_out" or any(s["result"] == "timed_out" for s in failed):
        return Diagnosis("执行超时", "GitHub 状态", "timed_out",
                         "检查最后执行的步骤和超时设置，定位耗时异常的操作。")
    if job["result"] == "startup_failure":
        return Diagnosis("启动失败", "GitHub 状态", "startup_failure",
                         "检查工作流配置和运行器是否可用。")
    for origin, text in [(source, log), ("检查注释", "\n".join(annotations))]:
        lines = [clean(line) for line in text.splitlines()]
        for category, pattern, advice in RULES:
            match = next((line for line in lines if re.search(pattern, line, re.I)), None)
            if match:
                return Diagnosis(category, origin, match, advice)
    location = "、".join(f"第 {s['number']} 步 {clean(s['name'])}" for s in failed)
    return Diagnosis("证据不足", "失败位置", location or clean(job["name"]),
                     "查看失败步骤中最早的具体报错。仅凭步骤名称或退出码无法确定原因。")
