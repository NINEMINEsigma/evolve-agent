"""Main Agent identity refresh tool."""

from __future__ import annotations

from abstract.tools.tool import TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, ToolPostprocessEffect, tool_result
from util.tool_results import output_from_data
from entity.constant import SOUL_META_CHARACTER_NAME_KEY
from entity.puretype import RefreshIdentityState, ToolAvailability, ToolDangerLevel
from entry.base_agent_loop import IMainSessionLoop
from interface.session_manager import ISessionManager
from system.soul import read_main_agent_identity

_REFRESH_IDENTITY_SCHEMA = {
    "description": """Queue an identity reload for this main session from the metadata sibling of its selected SOUL file (souls/A.md uses souls/A.md.meta).

The result previews the current request's identity. After the result is saved, the next model request applies a reload using the latest committed Profile. The current tool batch retains its original role; applied=false and pending=true describe a queued reload.
Missing or malformed metadata falls back to main-agent. A changed name is a new role under existing History visibility. Old private messages and role-owned resources are not renamed or transferred, and other sessions are unaffected.
Use after editing [character_name] in the selected SOUL metadata. Avatar-only edits do not require this tool.""",
    "parameters": {
        "type": "object",
        "properties": {},
    },
}


class RefreshIdentityTool(TypedTool[RefreshIdentityState]):
    def __init__(self) -> None:
        super().__init__(
            state_type=RefreshIdentityState,
            name="RefreshIdentity",
            toolset="core",
            schema=_REFRESH_IDENTITY_SCHEMA,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
            main_agent_only=True,
            is_async=True,
        )

    async def handle(self, execution: TypedToolExecution[RefreshIdentityState]) -> ToolHandlerResult[RefreshIdentityState]:
        context = execution.context
        loop = context.loop
        if not isinstance(loop, IMainSessionLoop):
            raise TypeError("Identity refresh requires a main-session Loop")
        current = loop.main_agent_identity
        identity = read_main_agent_identity(
            context.runtime_context.agentspace, context.llm_profile,
            owner_id=current.owner_id, revision=current.revision + 1,
        )
        return ToolHandlerResult[RefreshIdentityState](
            output=output_from_data(tool_result(
                success=True,
                applied=False, pending=True,
                main_agent_character_name=identity.character_name,
                soul_meta_file=identity.meta_logical_path or identity.soul_meta_file,
                meta_key=SOUL_META_CHARACTER_NAME_KEY,
            )),
            state=RefreshIdentityState(preview_identity=identity),
        )

    async def after_handle(self, execution: TypedToolExecution[RefreshIdentityState]) -> ToolPostprocessEffect:
        if execution.state is None:
            return ToolPostprocessEffect()
        context = execution.context
        loop = context.app.get_system(ISessionManager).get_loop(context.session_id)
        if loop is None or loop.loop is not context.loop:
            raise RuntimeError("Session Loop changed before identity reload was queued")
        loop.request_identity_refresh()
        return ToolPostprocessEffect()


TOOLSET = BaseToolSet(
    name="core",
    tools=(RefreshIdentityTool(),),
)
