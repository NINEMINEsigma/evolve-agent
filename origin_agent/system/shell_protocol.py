"""Framing for persistent PowerShell commands. All state changes run under the session lock."""
from __future__ import annotations

import base64
import re
import secrets
from collections.abc import Callable

from entity.constant import (
    SHELL_FRAME_MAX_CHARS, SHELL_PROTOCOL_VERSION, SHELL_REQUEST_MAX_CHARS, SHELL_TOKEN_BYTES,
)
from entity.error import ShellError
from entity.puretype import ShellCommandSnapshot, ShellReservation


# 不把请求交给交互提示符。退出此循环也必须退出宿主，避免退回无协议的命令行。
_STARTUP = r'''
Remove-Module PSReadLine -ErrorAction SilentlyContinue
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$evSeq = 0L
while ($true) {
    [Console]::WriteLine("[[@PREFIX@:${evSeq}:READY:-:-:NONE]]")
    $evLine = [Console]::ReadLine()
    if ($null -eq $evLine) { break }
    if (-not ($evLine -cmatch '^@VERSION@:([0-9]+):([CS]):([A-Za-z0-9+/=]*)$')) { continue }
    if ([long]$Matches[1] -ne ($evSeq + 1)) { break }
    $evSeq++
    $evKind = $Matches[2]
    $evBody = $Matches[3]
    [Console]::WriteLine("[[@PREFIX@:${evSeq}:START:-:-:NONE]]")
    $evReason = 'PARSE'
    $evCode = '-'
    $evOk = 0
    $evStarted = $false
    try {
        $evSource = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($evBody))
        $evBlock = [scriptblock]::Create($evSource)
        if ($evKind -ceq 'S') {
            $evReason = 'LAUNCH'
            . $evBlock
            if (-not $evStarted -or $null -eq $evExit) { break }
            $evCode = $evExit
            $evOk = [int]($evCode -eq 0)
        } else {
            $evReason = 'ERROR'
            . $evBlock
            $evOk = [int]$?
        }
        $evReason = if ($evOk) { 'OK' } else { 'ERROR' }
    } catch {
        if ($evKind -ceq 'S' -and $evStarted) { break }
        [Console]::Error.WriteLine($_.Exception.Message)
    }
    [Console]::WriteLine()
    [Console]::WriteLine("[[@PREFIX@:${evSeq}:END:${evOk}:${evCode}:${evReason}]]")
}
'''


def build_startup(shell_type: str, token: str) -> list[str]:
    if shell_type == "cmd":
        return ["/Q"]
    source = _STARTUP.replace("@PREFIX@", f"{SHELL_PROTOCOL_VERSION}:{token}")
    source = source.replace("@VERSION@", SHELL_PROTOCOL_VERSION)
    return ["-NoLogo", "-NoProfile", "-EncodedCommand", base64.b64encode(source.encode("utf-16le")).decode("ascii")]


def encode_command(sequence: int, text: str, *, script: bool) -> str:
    body = base64.b64encode(text.encode("utf-8")).decode("ascii")
    line = f"{SHELL_PROTOCOL_VERSION}:{sequence}:{'S' if script else 'C'}:{body}"
    if len(line) > SHELL_REQUEST_MAX_CHARS:
        raise ShellError("Encoded command exceeds the Shell request limit")
    return line


class ShellCommandProtocol:
    def __init__(
        self, token: str, emit: Callable[[str], None], boundary: Callable[[str], None],
    ) -> None:
        self.prefix = f"[[{SHELL_PROTOCOL_VERSION}:{token}:"
        self.emit = emit
        self.boundary = boundary
        self.snapshot = ShellCommandSnapshot(command_state="starting")
        self.sequence = 0
        self.lease: ShellReservation | None = None
        self.script = False
        self.ended = False
        self.reason = "NONE"
        self.pending = ""
        self.skip_newline = False

    def reserve(self, shell_id: str) -> ShellReservation:
        if self.snapshot.command_state != "idle":
            raise ShellError(f"Shell cannot accept commands: {self.snapshot.command_state}")
        self.lease = ShellReservation(shell_id=shell_id, command_id=self.sequence + 1,
                                      token=secrets.token_hex(SHELL_TOKEN_BYTES))
        self.snapshot.command_state = "reserved"
        return self.lease

    def release(self, lease: ShellReservation) -> None:
        if self.lease == lease and self.snapshot.command_state == "reserved":
            self.lease = None
            self.snapshot.command_state = "idle"

    def submit(self, lease: ShellReservation, text: str, *, script: bool) -> str:
        if self.lease != lease or self.snapshot.command_state != "reserved":
            raise ShellError("Invalid or expired Shell reservation")
        line = encode_command(lease.command_id, text, script=script)
        self.sequence = lease.command_id
        self.snapshot = ShellCommandSnapshot(command_state="submitted", command_id=self.sequence)
        self.script = script
        self.ended = False
        self.reason = "NONE"
        self.boundary("SUBMIT")
        return line

    def fail(self, *, closed: bool = False) -> None:
        self.lease = None
        self.snapshot.command_state = "closed" if closed else "unknown"
        self.boundary("CLOSED" if closed else "UNKNOWN")

    def _frame(self, fields: str) -> None:
        parts = fields.split(":")
        if len(parts) != 5 or parts[0] != str(self.sequence):
            self.fail()
            return
        _, phase, success, code, reason = parts
        state = self.snapshot.command_state
        if phase != "END" and (success, code, reason) != ("-", "-", "NONE"):
            self.fail()
            return
        if phase == "READY" and (state == "starting" or (state == "running" and self.ended)):
            self.snapshot.command_state = "idle"
            self.lease = None
        elif phase == "START" and state == "submitted":
            self.snapshot.command_state = "running"
        elif phase == "END" and state == "running" and not self.ended:
            valid_code = re.fullmatch(r"-?[0-9]+", code) is not None
            exit_code = int(code) if valid_code else None
            if (success not in ("0", "1") or reason not in ("OK", "ERROR", "PARSE", "LAUNCH")
                    or (success == "1") != (reason == "OK")
                    or (not self.script and reason == "LAUNCH")
                    or (code != "-" and not valid_code)
                    or valid_code != (self.script and reason in ("OK", "ERROR"))
                    or (exit_code is not None and (not -(2**31) <= exit_code < 2**31
                        or (exit_code == 0) != (success == "1")))):
                self.fail()
                return
            self.snapshot.command_success = success == "1"
            self.snapshot.command_exit_code = exit_code
            self.ended = True
            self.reason = reason
        else:
            self.fail()
            return
        self.boundary(phase)

    def feed(self, raw: str) -> str:
        # 保留可能跨块的前缀；匹配前后的可见文本按原顺序进入规范化器。
        data = self.pending + raw
        self.pending = ""
        visible: list[str] = []
        while data:
            if self.skip_newline:
                if data == "\r":
                    self.pending = data
                    break
                data = data.removeprefix("\r\n") if data.startswith("\r") else data.removeprefix("\n")
                self.skip_newline = False
            start = data.find(self.prefix)
            if start < 0:
                for size in range(min(len(data), len(self.prefix) - 1), 0, -1):
                    if data.endswith(self.prefix[:size]):
                        self.pending, data = data[-size:], data[:-size]
                        break
                if data:
                    visible.append(data)
                    self.emit(data)
                break
            if start:
                visible.append(data[:start])
                self.emit(data[:start])
                data = data[start:]
            end = data.find("]]", len(self.prefix))
            if (len(data) if end < 0 else end + 2) > SHELL_FRAME_MAX_CHARS:
                self.fail()
                break
            if end < 0:
                self.pending = data
                break
            self._frame(data[len(self.prefix):end])
            self.skip_newline = True
            data = data[end + 2:]
        return "".join(visible)
