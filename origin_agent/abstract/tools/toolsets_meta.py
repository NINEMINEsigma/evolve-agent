"""内置工具集元数据注册。

由 ToolDiscoverySystem 在全部工具模块显式注册后调用，接收同一 ToolRegistry。
未加载时系统提示词只显示 description（简述），加载后显示 usage_guide（详细说明）。
模块导入不注册元数据，也不取得 Application 或创建第二个注册表。
"""

from __future__ import annotations

from interface.tool_registry import IToolRegistry
from abstract.tools.tool import BaseToolSet
from entity.constant import INTERAGENT_TOOLSET_NAME


BUILTIN_TOOLSETS = (
    BaseToolSet(
        name="core",
        description="Essential tools: ask questions, list sessions and loaded main-session Loops, read indexed session conversation ranges with ReadSession, inspect own session metadata with GetSessionMeta, compress conversation history with CompressHistory or tool chains with CompressToolChains, manage session TODOs and goals, manage skills, load toolsets.",
        usage_guide="""The main Agent can use ReadTodos/UpdateTodos independently, or StartGoal to enter persistent goal mode; maintain progress notes and explicitly CloseGoal with a report.

Context and compression conventions:
- Call GetSessionMeta to read this session's ID, title, character name, approval mode, frontend connection state, latest prompt token measurement, effective context limit, remaining tokens, and automatic context-limit mode.
- When compression tools are available, decide whether to compress from remaining tokens and the expected size of the next work, not from a fixed used percentage. A small window with ample room does not need early compression; a large window can still be exhausted by one large read or tool chain. Re-check before large planned reads, long tool chains, or long replies when headroom may be insufficient. `prompt_tokens` reflects the last completed model request only (messages and tool results added after it are not counted); null means unmeasured.
- CompressHistory replaces older conversation rounds with your summary; CompressToolChains only summarizes complete tool chains. Both are critical. Outside YOLO mode they require user confirmation through a connected frontend: call them proactively only when approval_mode is "yolo" or frontend_connected is true; otherwise ask the user to confirm at the frontend first. Automatic over-limit handling is only a fallback.""",
        loaded_by_default=True,
    ),
    BaseToolSet(
        name="sandbox",
        description="Manage fast-mode global dynamic sandbox spaces through critical user-approved add/remove tools.",
        usage_guide="""Global dynamic sandbox spaces are shared by all Agents in fast mode.

- AddSandboxSpace and RemoveSandboxSpace are critical operations.
- Load this toolset only when the user needs to grant or revoke a global logical namespace.
- AddSandboxSpace never overwrites an existing name; remove the old space before adding changed configuration.
- is_readonly must be supplied explicitly. Read-only is enforced by Sandbox file APIs, not by OS-level process isolation.
- Sessions with locked loaded toolsets (including fixed built-in sessions) intentionally cannot load this management toolset.""",
    ),
    BaseToolSet(
        name="filesystem",
        description="Read, write, edit, delete, copy, move, and search files in logical namespaces; forward multiple media files to an explicit LLM profile.",
        usage_guide="""Filesystem tools operate on logical namespace prefixes (ws:, fork:, fix:, skills:, etc.).

Session variable pool conventions:
- After loading filesystem, ReadSessionVariables reads the current main session's entire variables directory, including nested groups, raw values, metadata and issues. Sub-agents read their parent pool.
- Values live in ws:sessions/<main_session_id>/variables/*.json as JSON numbers or strings; sibling <name>.json.meta files configure label, description, min, max, integer, percent and display.
- Write and PatchEdit modify files directly. Limits only produce diagnostics; they do not clamp values. percent=true displays raw value times 100 with a percent sign.
- Only the main Agent should settle shared state. Read before writing; concurrent file read-modify-write is not atomic. Regeneration and message deletion do not roll back file effects.
- A rejected pool limit is an error, not an empty pool. scan_complete=false and item issues must remain visible; repair unsupported paths before relying on complete state.

Multimodal Read conventions:
- The Read tool can read image, audio, and video files. Multimodal capability is automatically probed on first access — no manual probe call needed.
- The system probes BOTH tool-message and user-message multimodal paths. Results are cached per model+provider, so probing happens only once per unique model+provider combination.
- If the model supports image (or audio or video) in tool messages, Read delivers the content directly in the tool result as a multimodal content block.
- If the model supports image (or audio or video) only in user messages, Read still reads the file — the content is delivered via a follow-up user message after the current tool round completes. The tool result text will explicitly advise you to stop calling tools and respond directly to receive the media content.
- If both tool and user message paths are unsupported but a reference profile is configured, the content is forwarded to the referenced profile's model for a text description, returned in the `description` field.
- If both paths are unsupported and no reference is configured, Read returns an error and does not read the file.
- In the user-message fallback path, do NOT call any more tools after the result explicitly reports that media will be delivered in a follow-up user message — respond directly so that message is delivered to you in the next turn.

Explicit-profile media forwarding:
- After loading filesystem, call ReadForward with ordered paths, profile_name, and one prompt to analyze multiple image/audio/video files together. The former read_forward toolset is no longer registered; existing sessions must load filesystem explicitly if needed.
- Files retain their order and duplicates. Each media block is preceded by `File <1-based index>: <logical path> (<MIME type>)`; reference these numbers or paths in prompt. The prompt is appended exactly once.
- All files must be valid before a request is sent. Per-file limits are 20 MiB for images, 25 MiB for audio, and 50 MiB for video; generated compact content-block JSON, including Base64, labels, and prompt, must fit within 45 MiB. There is no separate file-count limit.
- ReadForward uses a complete snapshot of the named Profile and sends one user message through one logical chat call. Existing client/provider retries still apply; this is not a one-HTTP-request guarantee. The tool adds no retry, partial request, or split batch.
- Unlike Read's automatic media routing, ReadForward does not probe the caller's capabilities, use active/global reference fallback, or apply force_read_media_as_user. The target client must support every media block or report an error.
- Only response text is returned. ReadForward does not add raw media to the caller's History or schedule a user follow-up. It registers explicit workspace files for the reply and retires its managed client through the existing cleanup flow.""",
    ),
    BaseToolSet(
        name="shell",
        description="Create and control persistent interactive Windows ConPTY Shell sessions.",
        usage_guide="""Shell sessions preserve working directory, environment, and interactive process state across tool calls.

- Reuse an existing Shell when possible, including across response turns. If none is available, use StartShell to create a powershell, pwsh, or cmd session and submit the first command.
- A 30-second timeout ends only the current wait. The Shell keeps running in the background.
- Preserve shell_id and output.next_offset. Use ReadShell with that offset for subsequent normalized output.
- Use WriteShell to answer a CLI prompt or submit another command to the same Shell.
- InterruptShell sends Ctrl-C without destroying the Shell. StopShell force-stops the Shell and its process tree; use it only when the entire Shell must be destroyed. A completed command, an unfinished task, or the end of a response turn does not require stopping a reusable Shell.
- Command text does not expand ws:/fork: paths. Use namespace_env returned by StartShell.
- Use the returned EVOLVE_PYTHON environment reference for the Agent's Python interpreter and pip.
- Never use Shell tools in place of dedicated Read, Write, PatchEdit, SearchFiles, or Grep tools.""",
    ),
    BaseToolSet(
        name="code",
        description="Validate and evolve the agent's own source code.",
    ),
    BaseToolSet(
        name="frontend",
        description="Validate frontend builds by running package manager install and build.",
    ),
    BaseToolSet(
        name="lsp",
        description="Language server protocol diagnostics, references, definitions, and symbols.",
    ),
    BaseToolSet(
        name="progress",
        description="Create, update, and clear frontend progress bars for multi-step tasks.",
        usage_guide="""Progress bar conventions:
- When a task can be decomposed into 3 or more discrete steps, proactively call SetTaskProgress to create a progress bar before starting work.
- Use a stable task_id for the entire task lifecycle; reuse it on every update to overwrite the same bar rather than creating duplicates.
- Update the progress bar in real time after each step completes (increment current by 1), and set status to reflect the current phase.
- Set total to the number of planned steps and current to the number of completed steps.
- After all steps finish, set current equal to total and keep the progress bar visible — do NOT call ClearTaskProgress yet.
- The progress bar must remain visible until the user has reviewed and accepted the work. Only call ClearTaskProgress after user confirmation or explicit request to clean up.
- If the task is cancelled or aborted, call ClearTaskProgress to remove the stale bar.""",
    ),
    BaseToolSet(
        name="multiagent",
        description="Delegate independent work to ordinary sub-Agents or one-shot safe temporary Agents; discover and manage roles.",
        usage_guide="""Sub-agent conventions:
- After launching a sub-agent with RunSubAgent, you MUST wait for the [subagent-result] message before interacting with it again.
- Do NOT call ChatSubAgent to check whether the sub-agent is alive, to ask "are you there", or to urge it to respond faster. The system will reject such calls while the sub-agent is still generating its current response.
- Use ChatSubAgent only to reply to the sub-agent's questions, add missing context, or correct its direction AFTER you have received its latest response.
- Do NOT call ChatSubAgent just to send the initial prompt; put all initial context into the initial_prompt parameter of RunSubAgent.
- Within the same parent session, only one instance of a given sub-Agent name can be active or starting at a time. Reuse a suitable existing instance after its response; stop it first only if a restart is needed.

Task-agent conventions:
- Use RunTaskAgent to launch a one-shot task agent with a single prompt. It inherits a snapshot of the parent main session's active LLM Profile at call time; RunTaskAgent does not accept separate model or temperature parameters.
- A task agent can only use tools from its loaded toolsets and its execution authorization is capped at the `safe` danger level.
- LoadToolset may load additional toolsets when it is available, but loading never raises the `safe` danger-level cap.
- The result will be delivered as a [subagent-result] message when the task completes. Do not poll or chat with task agents.
- Use StopTaskAgent with the session_id if a task agent must be terminated early.
- Task agents are fire-and-forget: no history is saved, no persistent session.

Delegation choices:
- Proactively delegate substantial, bounded research, specialist work, or independent review when it improves quality, context use, or parallel progress; do not wait for an explicit user request to delegate.
- Prefer RunTaskAgent for self-contained, one-shot work that needs only available safe tools and a text result. Put all necessary context into prompt; it has no inherited main conversation History or system prompt.
- For authorized writes, specialist roles, continuing interaction, or explicitly saved History, consider RunSubAgent with a suitable runnable character instead. These requirements exclude a temporary Agent, not delegation itself.
- Handle small or tightly coupled work directly when handoff costs outweigh the benefit. Read relevant delegation guidance from the mod catalog for classification and coordination details.
- After dispatch, continue independent work; waiting for feedback before another exchange does not require stopping all main-Agent work. Do not poll, duplicate assigned work, or write concurrently to the same files or shared state.
- Process pending approvals, check returned evidence and limitations, and integrate the result before claiming completion. Tool loading and delegation never expand authorization.""",
    ),
    BaseToolSet(
        name="extools",
        description="Archive tools, diff tools.",
    ),
    BaseToolSet(
        name="cron",
        description="Schedule, list, cancel, trigger, and copy one-shot background cron tasks; wait reminders.",
        usage_guide="""Cron tool conventions:
- Scheduled tasks are background one-shot tasks, not a batch queue or an automatic loop mechanism.
- Periodic work, polling, or long-running observation must be expressed as recursive scheduling: wait for the task result, then schedule the next one-shot task.
- Raw scheduled-task output is internal Agent input and log content, not a user message; if the user needs the result, actively summarize it.""",
    ),
    BaseToolSet(
        name=INTERAGENT_TOOLSET_NAME,
        description="Communicate with, create, inspect, and terminate other main sessions in this instance without MCP or HTTP.",
        usage_guide="""Use the core ListSessions tool to discover local main-session IDs. For same-instance communication, prefer SendSessionMessage over a self MCP connection or dynamic HTTP endpoints.
- SendSessionMessage queues text for another session's main Agent, using your actual sender identity. Acceptance does not mean consumption or a completed reply. The recipient can use the same tool to reply to your sender_session_id. Avoid repeated sends after uncertain results and unsolicited reply loops.
- ReadSessionConversation includes saved system statuses and embedded user inputs, excludes context extensions (including mods), and skips blank bodies before counting. Its index/length/next_index pagination is the same as interagent MCP ReadSession, not core ReadSession's start_index/end_index ranges. Restart at index=0 after upgrading from the previous counting rule.
- GetSessionUsage and ListLLMProfiles are read-only queries; a registered Profile name does not guarantee a working model.
- CreateSession creates a YOLO main session with an optional Profile and archived sources; it does not start a reply. SendSessionMessage separately when needed. TerminateSession stops and archives another main session, not the calling session or a fixed built-in session.
- Only the main Agent can send, create or terminate. Sending is dangerous; creation and termination are critical and require user confirmation outside YOLO. The receiving session runs under its own approval mode. Loading this toolset never bypasses approval.
- Use interagent MCP for other instances, not for same-instance communication.""",
    ),
    BaseToolSet(
        name="dynamic",
        description="Register, unregister, and list dynamic HTTP POST endpoints for real-time callbacks.",
    ),
    BaseToolSet(
        name="archive",
        description="Compress and decompress files and directories into archives (zip, tar, 7z).",
    ),
    BaseToolSet(
        name="automation",
        description="Desktop automation: window management, mouse, keyboard, screen capture, template matching.",
    ),
    BaseToolSet(
        name="browser",
        description="Browser control via CDP: navigate, click, type, scroll, screenshot, query elements.",
    ),
)


def register_builtin_toolset_descriptions(registry: IToolRegistry) -> None:
    """Merge the fixed metadata objects after all built-in tool declarations."""
    for toolset in BUILTIN_TOOLSETS:
        registry.register_toolset(toolset, merge=True)
