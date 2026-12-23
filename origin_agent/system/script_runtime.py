"""Build child environments and Python invocation data without starting a process."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from entity.constant import SCRIPT_MAX_BYTES, SHELL_PROTOCOL_VERSION, SHELL_REQUEST_MAX_CHARS
from entity.error import ShellError
from entity.puretype import PreparedScript
from interface.filesystem import IFileSystem


def default_python_environment() -> dict[str, str]:
    """Return child-only overrides. Keep the venv path, not its resolved symlink."""
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    executable = Path(sys.executable)
    if not executable.is_absolute() or not filesystem.is_file(executable):
        raise OSError("The instance Python executable is unavailable")
    directory = str(executable.parent)
    path = os.environ.get("PATH", "")
    overrides = {
        "EVOLVE_PYTHON": str(executable),
        "PATH": directory + os.pathsep + path if path else directory,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    if sys.platform == "win32":
        overrides["NoDefaultCurrentDirectoryInExePath"] = "1"
    # 使用绝对名称查找，防止 Windows 的 which 先搜索宿主当前目录。
    name = "python.exe" if sys.platform == "win32" else "python"
    candidate = filesystem.which(str(executable.parent / name))
    if candidate is None or not os.path.samestat(filesystem.stat(candidate), filesystem.stat(executable)):
        # 独立执行仍可用实例绝对路径；Shell 须在启动时明确拒绝不兼容环境。
        overrides["EVOLVE_PYTHON_FALLBACK"] = str(executable)
    return overrides


# 只在新解释器中运行。核对与编译使用同一次读取的字节，不再次打开入口文件。
_PYTHON_ENTRY = '''
def _run():
    import base64, hashlib, json, os, sys
    path, digest, limit, args = json.loads(base64.b64decode(sys.argv[1]))
    with open(path, 'rb') as stream:
        source = stream.read(limit + 1)
    if len(source) > limit or hashlib.sha256(source).hexdigest() != digest:
        raise SystemExit('Script changed since approval; execution blocked')
    sys.argv = [path, *args]
    sys.path[:0] = [os.path.dirname(path), os.getcwd()]
    global __file__, _run
    __file__ = path
    del _run
    exec(compile(source, path, 'exec', dont_inherit=True), globals())
_run()
'''


class PythonAdapter:
    @staticmethod
    def build_argv(prepared: PreparedScript) -> list[str]:
        payload = json.dumps([
            str(prepared.expected_script), hashlib.sha256(prepared.content).hexdigest(),
            SCRIPT_MAX_BYTES, prepared.request.args,
        ], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return [sys.executable, "-I", "-X", "utf8", "-u", "-c", _PYTHON_ENTRY,
                base64.b64encode(payload).decode("ascii")]

    @staticmethod
    def build_shell_line(prepared: PreparedScript) -> str:
        """Return the S command body; the protocol adds the sequence and outer encoding."""
        # 仅固定引导代码与 Base64 数据传给 .NET，不拼接用户提供的 PowerShell 语法。
        arguments = subprocess.list2cmdline(PythonAdapter.build_argv(prepared)[1:])
        line = f"""
$evProcess = [System.Diagnostics.Process]::new()
$evStarted = $false
$evExit = $null
try {{
    $evPython = Get-Command -Name python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1
    $evLocation = Get-Location
    if ($evLocation.Provider.Name -ne 'FileSystem') {{ throw 'Expected a filesystem directory' }}
    $evProcess.StartInfo.UseShellExecute = $false
    $evProcess.StartInfo.FileName = $evPython.Source
    $evProcess.StartInfo.WorkingDirectory = $evLocation.ProviderPath
    $evProcess.StartInfo.Arguments = '{arguments.replace("'", "''")}'
    $evStarted = $evProcess.Start()
    if (-not $evStarted) {{ throw 'Python did not start' }}
    $evProcess.WaitForExit()
    $evExit = $evProcess.ExitCode
}} finally {{
    $evProcess.Dispose()
}}
"""
        # 提交前还需以真实命令序号复核整行长度。
        if len(f"{SHELL_PROTOCOL_VERSION}:1:S:") + len(base64.b64encode(line.encode())) > SHELL_REQUEST_MAX_CHARS:
            raise ShellError("Encoded script request exceeds the Shell line limit")
        return line
