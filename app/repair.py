"""在临时目录中处理上传的源码。只运行固定的格式化工具，不导入或执行源码。"""
import ast
import difflib
import re
import subprocess
import sysconfig
import tempfile
from pathlib import Path


def executable():
    root = Path(__file__).resolve().parents[1]
    for directory in (root / ".venv" / "format" / "bin", Path(sysconfig.get_path("scripts"))):
        for name in ("ruff.exe", "ruff"):
            path = directory / name
            if path.is_file():
                return str(path)
    raise ValueError("未找到 Ruff，请在当前 Python 环境安装项目依赖。")


def format_once(content):
    command = [executable(), "format", "--isolated", "--no-cache", "--stdin-filename", "input.py", "-"]
    try:
        with tempfile.TemporaryDirectory() as work:
            process = subprocess.run(command, cwd=work, input=content, capture_output=True,
                                     timeout=10, shell=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("格式化工具启动失败或超时。") from exc
    if process.returncode:
        raise ValueError("Ruff 无法格式化这个文件，请检查 Python 版本或语法。")
    return process.stdout


def tree(content):
    try:
        content.decode("utf-8-sig")
        parsed = ast.parse(content, type_comments=True)
        compile(parsed, "input.py", "exec", dont_inherit=True)
        return ast.dump(parsed)
    except (SyntaxError, ValueError, RecursionError, UnicodeError) as exc:
        raise ValueError("只支持语法有效的 UTF-8 Python 源文件。") from exc


def repair(path, content):
    if (not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*\.py", path)
            or any(part in {".", "..", ".git"} for part in path.lower().split("/"))):
        raise ValueError("请输入仓库内的相对路径，例如 src/main.py。")
    if len(content) > 256 * 1024 or not content.strip():
        raise ValueError("请选择非空且不超过 256 KiB 的 Python 源文件。")
    before = tree(content)
    fixed = format_once(content)
    if fixed == content:
        return fixed, ""
    if before != tree(fixed):
        raise ValueError("格式化改变了语法树，已阻止生成补丁。")
    if format_once(fixed) != fixed:
        raise ValueError("二次格式化仍有变化，已阻止生成补丁。")
    # 保留 CRLF、BOM 和文件末尾没有换行的情况，供 git apply 使用。
    lines = difflib.unified_diff(content.decode().splitlines(True), fixed.decode().splitlines(True),
                                 fromfile="a/" + path, tofile="b/" + path)
    patch = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                    for line in lines)
    return fixed, patch
