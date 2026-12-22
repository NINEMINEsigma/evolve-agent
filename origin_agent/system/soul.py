"""Select a SOUL file and read its optional sibling metadata."""

from __future__ import annotations

import logging
from os.path import abspath
from pathlib import Path

from entity.constant import (
    DEFAULT_MAIN_AGENT_CHARACTER_NAME,
    DEFAULT_SOUL_FILE,
    META_FILE_SUFFIX,
    Namespace,
    SOUL_META_CHARACTER_NAME_KEY,
)
from entity.error import MetaFormatError
from entity.puretype.soul import MainAgentIdentity, SoulFileSelection
from entity.puretype.llm import LLMProfile
from interface.filesystem import IFileSystem
from util.file_metadata import parse_meta_content

logger = logging.getLogger(__name__)


def resolve_soul_files(
    agentspace: Path,
    profile: LLMProfile | None,
) -> SoulFileSelection:
    """Resolve the saved filename or legacy path without silently changing identity."""
    soul_file = profile.soul_file if profile is not None and profile.soul_file else DEFAULT_SOUL_FILE
    soul_path = Path(agentspace) / soul_file
    meta_path = Path(f"{soul_path}{META_FILE_SUFFIX}")
    # 只做词法路径归一化；正文和meta仍沿配置路径读取，不改为链接目标路径。
    root = Path(abspath(agentspace))
    meta_logical_path: str | None = None
    try:
        relative = Path(abspath(meta_path)).relative_to(root)
    except ValueError:
        pass
    else:
        if relative.parts:
            meta_logical_path = f"{Namespace.WS.value}:{relative.as_posix()}"
    return SoulFileSelection(
        soul_file=soul_file,
        soul_path=soul_path,
        meta_path=meta_path,
        meta_logical_path=meta_logical_path,
    )


def read_soul_metadata(
    selection: SoulFileSelection,
) -> tuple[dict[str, str], str | None]:
    """Read optional metadata, reporting only recognized configuration errors."""
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    try:
        content = filesystem.read_text(selection.meta_path, encoding="utf-8")
        return parse_meta_content(content), None
    except FileNotFoundError:
        return {}, None
    except (OSError, UnicodeDecodeError, MetaFormatError) as error:
        logger.warning("Failed to read SOUL metadata %s: %s", selection.meta_path, error)
        detail = str(error) if isinstance(error, MetaFormatError) else type(error).__name__
        return {}, f"Invalid SOUL metadata: {detail}"


def read_main_agent_identity(
    agentspace: Path,
    profile: LLMProfile | None,
    *,
    owner_id: str,
    revision: int,
) -> MainAgentIdentity:
    """Build an identity snapshot without installing it in any session."""
    selection = resolve_soul_files(agentspace, profile)
    metadata, _ = read_soul_metadata(selection)
    name = metadata.get(SOUL_META_CHARACTER_NAME_KEY, "").strip()
    return MainAgentIdentity(
        character_name=name or DEFAULT_MAIN_AGENT_CHARACTER_NAME,
        soul_file=selection.soul_file,
        soul_meta_file=f"{selection.soul_file}{META_FILE_SUFFIX}",
        meta_logical_path=selection.meta_logical_path,
        owner_id=owner_id,
        revision=revision,
    )
