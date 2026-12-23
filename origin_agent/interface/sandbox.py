from __future__ import annotations

import os
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import BinaryIO, TYPE_CHECKING

from entity.constant import FILESYSTEM_READ_DEFAULT_LINES, SEARCH_PROCESS_STDERR_MAX_BYTES, Namespace
from entity.puretype import BoundedProcessResult, DynamicSandboxSpace, ProcessLineStreamResult
from .runtime_system import IDPRuntimeSystem

if TYPE_CHECKING:
    from system.context import RuntimeContext
    from system.sandbox import Access, ResolvedPath


class ISandboxDirectoryEntry(ABC):
    """Expose directory metadata without granting access to entry contents."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def logical(self) -> str: ...

    @abstractmethod
    def is_file(self) -> bool: ...

    @abstractmethod
    def is_dir(self) -> bool: ...

    @abstractmethod
    def is_symlink(self) -> bool: ...

    @abstractmethod
    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result: ...

    @abstractmethod
    def lstat(self) -> os.stat_result: ...


class ISandboxReadAccess(ABC):
    """Read one authorized physical target without resolving its namespace again."""

    @property
    @abstractmethod
    def logical(self) -> str: ...

    @property
    @abstractmethod
    def real(self) -> Path: ...

    @property
    @abstractmethod
    def namespace(self) -> str: ...

    @abstractmethod
    def exists(self) -> bool: ...

    @abstractmethod
    def is_file(self) -> bool: ...

    @abstractmethod
    def is_dir(self) -> bool: ...

    @abstractmethod
    def is_symlink(self) -> bool: ...

    @abstractmethod
    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result: ...

    @abstractmethod
    def lstat(self) -> os.stat_result: ...

    @abstractmethod
    def read_bytes(self) -> bytes: ...

    @abstractmethod
    def read_text(self, *, encoding: str = "utf-8", errors: str = "strict") -> str: ...

    @abstractmethod
    def read(
        self, offset: int = 0, limit: int = FILESYSTEM_READ_DEFAULT_LINES, *,
        strict_utf8: bool = False,
    ) -> str: ...

    @abstractmethod
    def open_binary(self) -> BinaryIO: ...

    @abstractmethod
    def iterdir(self) -> Iterator[ISandboxDirectoryEntry]: ...


class ISandbox(IDPRuntimeSystem, ABC):
    """Declare logical path, dynamic-space and subprocess sandbox operations."""

    @property
    @abstractmethod
    def context(self) -> RuntimeContext:
        """Return the immutable runtime context owned by the sandbox."""
        ...

    @property
    @abstractmethod
    def agentspace(self) -> Path:
        """Return the physical ws namespace root."""
        ...

    @abstractmethod
    def list_dynamic_spaces(self) -> list[DynamicSandboxSpace]:
        """Return configured dynamic spaces as independent snapshots."""
        ...

    @abstractmethod
    def list_dynamic_spaces_with_availability(self) -> list[tuple[DynamicSandboxSpace, bool]]:
        """Return dynamic-space snapshots with current directory availability."""
        ...

    @abstractmethod
    def normalize_dynamic_space_path(self, raw_path: str) -> str:
        """Normalize and validate a dynamic-space absolute path."""
        ...

    @abstractmethod
    def add_dynamic_space(
        self,
        *,
        name: str,
        path: str,
        description: str,
        is_readonly: bool,
        session_id: str = ""
        ) -> tuple[DynamicSandboxSpace, bool]:
        """Add one fast-mode dynamic space idempotently."""
        ...

    @abstractmethod
    def update_dynamic_space(
        self,
        name: str,
        *,
        path: str,
        description: str,
        is_readonly: bool,
        session_id: str = ""
        ) -> DynamicSandboxSpace:
        """Update one dynamic space without changing its name."""
        ...

    @abstractmethod
    def remove_dynamic_space(
        self,
        name: str,
        *,
        session_id: str = ""
        ) -> bool:
        """Remove one dynamic space idempotently."""
        ...

    @abstractmethod
    def is_namespaced_path(self, path: str) -> bool:
        """Check whether a logical path uses a configured namespace."""
        ...

    @abstractmethod
    def resolve(
        self,
        logical: str,
        access: Access
        ) -> ResolvedPath:
        """Resolve a logical path after namespace and access validation."""
        ...

    @abstractmethod
    def resolve_read(self, logical: str) -> ResolvedPath:
        """Resolve a logical path for read access."""
        ...

    @abstractmethod
    def resolve_write(self, logical: str) -> ResolvedPath:
        """Resolve a logical path for write access."""
        ...

    @abstractmethod
    def bind_read(self, logical: str) -> ISandboxReadAccess:
        """Bind read authorization and its namespace root in one snapshot."""
        ...

    @abstractmethod
    def stat(self, logical: str, *, follow_symlinks: bool = True) -> os.stat_result:
        """Inspect an authorized logical path without hiding filesystem errors."""
        ...

    @abstractmethod
    def read_bytes(self, logical: str) -> bytes:
        """Read bytes from an authorized logical path."""
        ...

    @abstractmethod
    def open_read(self, logical: str) -> BinaryIO:
        """Open an authorized binary stream; its caller owns closing it."""
        ...

    @abstractmethod
    def namespace_bases(self) -> dict[str, Path]:
        """Return currently available namespace roots."""
        ...

    @abstractmethod
    def get_base(self, ns: Namespace) -> Path:
        """Return one namespace's physical root."""
        ...

    @abstractmethod
    def run(
        self,
        args: list[str],
        *,
        cwd_ns: str = "ws:",
        timeout: int | None = None,
        extra_env: dict[str, str] | None = None,
        session_id: str = ""
        ) -> subprocess.CompletedProcess:
        """Run a synchronous subprocess inside the logical sandbox."""
        ...

    @abstractmethod
    async def run_async(
        self,
        args: list[str],
        *,
        cwd_ns: str = "ws:",
        timeout: int | None = None,
        extra_env: dict[str, str] | None = None,
        session_id: str = ""
        ) -> subprocess.CompletedProcess:
        """Run a subprocess asynchronously inside the logical sandbox."""
        ...

    @abstractmethod
    async def run_bounded(
        self, args: list[str], *, cwd_ns: str, expected_cwd: Path,
        script_ns: str, expected_script: Path, timeout: float,
        extra_env: dict[str, str], session_id: str, limit: int,
    ) -> BoundedProcessResult:
        """Recheck approved paths before starting a non-interactive bounded process."""
        ...

    @abstractmethod
    async def run_async_line_processor(
        self,
        args: list[str],
        *,
        cwd_ns: str = "ws:",
        on_stdout_line: Callable[[bytes], bool],
        timeout: int | None = None,
        extra_env: dict[str, str] | None = None,
        session_id: str = "",
        stderr_byte_limit: int = SEARCH_PROCESS_STDERR_MAX_BYTES
        ) -> ProcessLineStreamResult:
        """Consume sandboxed subprocess output line by line."""
        ...

    @abstractmethod
    def kill_active(self, session_id: str) -> None:
        """Request termination of all sandbox processes owned by a session."""
        ...

    @abstractmethod
    def read(
        self,
        logical: str,
        offset: int = 0,
        limit: int = 100,
        *,
        strict_utf8: bool = False
        ) -> str:
        """Read a sandbox file with line pagination and encoding policy."""
        ...

    @abstractmethod
    def ensure_parent_directories(self, logical: str) -> list[str]:
        """Create missing parent directories and return their logical paths."""
        ...

    @abstractmethod
    def write(
        self,
        logical: str,
        content: str
        ) -> None:
        """Write text to a sandbox path without newline normalization."""
        ...

    @abstractmethod
    def write_bytes_atomic(
        self, logical: str, content: bytes, *, overwrite: bool = False,
    ) -> None:
        """Publish complete bytes via a sibling temporary file; default to no overwrite."""
        ...

    @abstractmethod
    def append(
        self,
        logical: str,
        content: str
        ) -> None:
        """Append text to an existing sandbox file."""
        ...

    @abstractmethod
    def exists(self, logical: str) -> bool:
        """Check whether a logical sandbox path exists."""
        ...

    @abstractmethod
    def list_dir(self, logical: str) -> list[str]:
        """List one logical sandbox directory."""
        ...

    @abstractmethod
    def copy(
        self,
        logical_src: str,
        logical_dst: str
        ) -> ResolvedPath:
        """Copy one sandbox file and return its actual destination."""
        ...

    @abstractmethod
    def copy_folder(
        self,
        logical_src: str,
        logical_dst: str
        ) -> ResolvedPath:
        """Copy one sandbox directory and return its destination."""
        ...

    @abstractmethod
    def move(
        self,
        logical_src: str,
        logical_dst: str
        ) -> ResolvedPath:
        """Move one sandbox path and return its actual destination."""
        ...

    @abstractmethod
    def delete(self, logical: str) -> None:
        """Delete one sandbox file or empty directory."""
        ...

    @abstractmethod
    def resolve_abs(self, logical: str) -> str:
        """Resolve a logical path to an absolute physical string."""
        ...

    @abstractmethod
    def create_folder(
        self,
        logical: str,
        parents: bool = True
        ) -> None:
        """Create one sandbox directory."""
        ...

    @abstractmethod
    def delete_folder(self, logical: str) -> None:
        """Recursively delete one sandbox directory."""
        ...

    @abstractmethod
    def is_file(self, logical: str) -> bool:
        """Check whether a logical path is a file."""
        ...

    @abstractmethod
    def is_dir(self, logical: str) -> bool:
        """Check whether a logical path is a directory."""
        ...

    @abstractmethod
    def count_lines(self, logical: str) -> int:
        """Count logical file lines without changing file contents."""
        ...
