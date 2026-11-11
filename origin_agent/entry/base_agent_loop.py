"""Agent Loop 抽象基类 + Inbox/InboxMessage 消息队列。

所有 Agent 循环（ParentAgentLoop、SubAgentLoop、GroupChatLoop）继承 ``BaseAgentLoop``。
``BaseAgentLoop`` 只提供所有循环共用的生命周期、收件箱机制和 sink 抽象；
``BasePrivateChatAgentLoop`` 继承它，补充 1-on-1 私聊循环所需的标准历史、
LLM 调用、工具执行和 hooks 能力。
"""

from __future__ import annotations

from interface.agentspace_service import IAgentspaceService
from interface.filesystem import IFileSystem
from interface.frontend_sink import IFrontendSink
from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.session_metadata_service import ISessionMetadataService
from interface.tool_registry import IToolRegistry

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Awaitable, Callable, ContextManager, TYPE_CHECKING

from pydantic import BaseModel, PrivateAttr

from entity.puretype import (
    Role,
    Loop,
    LoopContinuationState,
    GoalMutationGuard, GoalStatus,
    ToolAvailability,
    ToolCallRequest,
    SessionMessageEntry,
    SessionHistorySkeletonResponse,
    SessionHistoryPageResponse,
    SessionHistoryResourcesResponse,
    SessionMediaListResponse,
    SessionMediaUpdateResponse,
    TokenUsageRecord,
    AgentContextLimit,
    AgentContextUsage,
    Usage,
    MessageContent,
    MessageHookDefinition,
    LLMProfile,
    MainAgentIdentity,
    MainAgentRequestSnapshot,
    MessageMetrics,
    InputDelivery,
    ShutdownInputReport,
    QueuedMessage,
    MainSessionInterruptResult,
    MainSessionActivitySource,
    MainSessionActivityPhase,
    MainSessionActivitySnapshot,
    ActivityEvent,
    ActivityEventDraft,
    ActivityEventKind,
    ActivityEventPhase,
    ActivityEventStatus,
    SessionTerminationResult,
    SessionMessageEditResult,
    SessionMessageDeletionResult,
    SessionRegenerateResult,
    SessionToolResources,
    SessionMergeResult,
)
from entity.messages import (
    History,
    BaseMessage,
    ToolResultMessage,
    CharacterConversationMessage,
    CharacterMessage,
    MessageBlock,
    MediaBlock,
    TextBlock,
)
from entity.constant import (
    ApplicationState, InputDeliveryState, ShutdownReason,
    USER_CHARACTER_NAME, SYSTEM_CHARACTER_NAME,
    INHERIT_LAST_ROUNDS,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS,
    MAIN_SESSION_INTERRUPT_TIMEOUT,
    MAIN_SESSION_INTERRUPT_FORCE_CANCEL_TIMEOUT,
    DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE_STATUS,
)
from entry.agent_support.messages import (
    build_full_history_messages,
    collect_all_hooks_context,
    collect_hook_system_prompts,
    load_message_hooks,
)
from entry.agent_support.multimodal import (
    content_to_text,
    blocks_from_dicts,
    content_to_serializable,
    project_message_display_content,
    extract_tool_call_meta,
    extract_tool_embedded_messages,
)
from entity.error import (
    HistoryMediaConflictError,
    HistoryMediaNotFoundError,
)
from entry.history_media import (
    build_media_history_candidate,
    count_history_media,
    ensure_history_media_identity,
    find_history_media,
    project_history_media,
    project_media_item,
    reuse_unchanged_media_blocks,
)
from system.session_store import SessionStore
from entity.error import ApplicationStoppingError, HistoryPersistenceError, LifecycleFailure, TokenUsageStorageError

if TYPE_CHECKING:
    from entity.puretype_after import SessionExportHistorySource
    from system.context import RuntimeContext
    from system.application import Application
    from interface.agent_sink import IAgentSink
    from entry.tool_post_dispatch import PreparedToolResult, ToolInputInjector
    from entry.session_message_queue import SessionMessageQueue

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Inbox / InboxMessage — 带类型的消息队列
# ---------------------------------------------------------------------------

class InboxMessage(BaseModel):
    """收件箱消息基类。"""
    content: str = ""
    character_name: str = SYSTEM_CHARACTER_NAME

    def to_text(self) -> str:
        """转换为注入 LLM 历史的文本。子类按需重写。"""
        return self.content


class UserMessage(InboxMessage):
    """来自用户/父Agent的文本消息。"""
    character_name: str = USER_CHARACTER_NAME


class Inbox:
    """由 InputDeliveryBuffer 驱动的子会话收件箱。

    主会话使用 SessionMessageQueue；子会话保留 InboxMessage 业务类型，
    但每条输入先登记全局 sequence，再由消费方确认 History 状态。
    """

    def __init__(self, runtime: IRuntimeSystem) -> None:
        from entry.input_delivery import InputDeliveryBuffer

        self._buffer = InputDeliveryBuffer[InboxMessage](runtime)
        self._wake_event: asyncio.Event = asyncio.Event()
        self._wake_event.set()  # 初始允许首轮 LLM 调用

    def put(self, msg: InboxMessage) -> int:
        """登记消息并唤醒等待中的循环。"""
        sequence = self._buffer.accept(msg)
        self._wake_event.set()
        return sequence

    def pending_deliveries(self) -> list[InputDelivery[InboxMessage]]:
        """返回尚未完成 History 交接的输入记录。"""
        return self._buffer.uncommitted()

    def reserve_pending(self, *, reservation_id: str) -> list[InputDelivery[InboxMessage]]:
        return self._buffer.reserve_pending(reservation_id=reservation_id)

    def reserve_shutdown(self, *, reservation_id: str) -> list[InputDelivery[InboxMessage]]:
        return self._buffer.reserve_shutdown(reservation_id=reservation_id)

    def mark_appended(
        self,
        sequence: int,
        history_index: int
        ) -> None:
        self._buffer.mark_appended(sequence, history_index)

    def mark_persisted(self, sequences: list[int]) -> None:
        self._buffer.mark_persisted(sequences)

    def mark_ephemeral(self, sequences: list[int]) -> None:
        self._buffer.mark_ephemeral(sequences)

    def release_reservation(self, reservation_id: str) -> None:
        self._buffer.release_reservation(reservation_id)

    def freeze(self) -> None:
        self._buffer.freeze()
        self._wake_event.set()

    async def wait(self) -> None:
        """阻塞直到有新消息或收件箱被冻结。"""
        self._wake_event.clear()
        await self._wake_event.wait()

    def wake(self) -> None:
        """立即唤醒等待中的循环。"""
        self._wake_event.set()

    @property
    def frozen(self) -> bool:
        return self._buffer.frozen

    @property
    def has_pending(self) -> bool:
        return bool(self._buffer.uncommitted())

    @property
    def buffer(self):
        """返回内部记录表，仅供所属 SubAgentLoop 完成交接。"""
        return self._buffer


# ---------------------------------------------------------------------------
# ToolContext — 传递给工具 handler 的运行时上下文
# ---------------------------------------------------------------------------

class ToolContext(BaseModel):
    """工具执行时注入的运行时上下文。

    替代旧的全局导入模式（如 get_runtime_context()），
    工具 handler 通过此对象访问当前 loop 和会话上下文。
    """
    model_config = {"arbitrary_types_allowed": True}

    loop: BaseAgentLoop
    session_id: str = ""
    # 当前回复轮次的唯一 ID；所有明确 ws: 文件接触共用该 ID。
    round_id: str
    # 非持久化 LLM 流标识，用于撤销当前流中未接受或被压缩的工具卡片。
    stream_id: str = ""
    # 当前执行 agent 的角色名 — 多 agent 模式下由 ToolExecutor/Worker 注入，
    # 空 = 未指定（handler 回退到 loop.current_character_agent）
    character_name: str = ""
    # 当前请求或固定实例的完整配置；None明确表示无配置，不隐式读取全局。
    llm_profile: LLMProfile | None = None
    goal_guard: GoalMutationGuard | None = None

    _evolution_requested: bool = PrivateAttr(default=False)

    def request_evolution(self) -> None:
        """登记本次工具调用的进化意图（非持久化）。

        仅作调用级标记；所属 Loop 在真实工具结果严格保存后才消费
        并请求关闭（D6），保存失败或中断占位不会触发进化成功。
        """
        self._evolution_requested = True

    def consume_evolution_request(self) -> bool:
        """读取并清除意图标记；仅由工具执行收尾路径调用。"""
        requested = self._evolution_requested
        self._evolution_requested = False
        return requested

    @property
    def app(self) -> Application:
        from system.application import Application
        return Application.current()

    @property
    def runtime_context(self) -> RuntimeContext:
        return self.app.get_system(IRuntimeSystem).context

    @property
    def resource_session_id(self) -> str:
        """返回长期资源归属的主会话 ID。"""
        return self.loop.get_resource_session_id()

    @property
    def sink(self) -> IAgentSink:
        return self.loop.get_sink()

    @property
    def is_interrupted(self) -> bool:
        return self.loop.is_interrupted()

    def agentspace_access(
        self,
        paths: list[tuple[str, bool]],
    ) -> ContextManager[None]:
        """登记本轮明确接触的 ws: 路径；失败时由工具 fail-closed。"""
        from entity.puretype import AgentspaceLockOwner

        owner = AgentspaceLockOwner(
            owner_id=self.round_id,
            session_id=self.session_id,
            character_name=self.character_name,
            round_id=self.round_id,
        )
        return self.app.get_system(IAgentspaceService).agent_access(owner, paths)


# ---------------------------------------------------------------------------
# _serialize_message_entry — 公共消息序列化函数
# ---------------------------------------------------------------------------

def _serialize_message_entry(
    msg: BaseMessage,
    index: int,
    fallback_character: str = "assistant",
    metrics: MessageMetrics | None = None
    ) -> SessionMessageEntry:
    """将单条 History 消息序列化为前端展示用的 SessionMessageEntry。

    统一 BaseAgentLoop / MultiAgentLoop 两处 get_session_messages 的序列化逻辑，
    修复 MultiAgentLoop 中 str(raw_content) 的 bug（应使用 content_to_text）。
    """
    content = project_message_display_content(msg)

    # character_name: CharacterMessage 有角色名，否则回退到 fallback
    character_name = (
        msg.character_name
        if isinstance(msg, CharacterMessage)
        else fallback_character
    )

    # CharacterConversationMessage 专属字段
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None
    message_suffix: str | None = msg.get_message_suffix(None)
    dynamic_message_suffix: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None

    if isinstance(msg, CharacterConversationMessage):
        visible_characters = msg.visible_characters or None
        response_characters = msg.response_characters or None
        message_suffix = msg.get_message_suffix(None)
        dynamic_message_suffix = msg.dynamic_message_suffix or None
        reasoning_content = msg.reasoning or None
        if msg.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ]

    requires_response = True if msg.role == Role.USER else None

    # SystemStatusMessage 标记（对 LLM 不可见，仅前端展示用）
    from entity.messages import SystemStatusMessage
    is_system_status = isinstance(msg, SystemStatusMessage)

    # 工具元信息与业务正文分离。
    tool_call_meta: dict[str, Any] | None = None
    if isinstance(msg, ToolResultMessage):
        tool_call_meta = extract_tool_call_meta(msg)

    return SessionMessageEntry(
        role=msg.role.value,
        content=content,
        index=index,
        character_name=character_name,
        visible_characters=visible_characters,
        response_characters=response_characters,
        message_suffix=message_suffix,
        dynamic_message_suffix=dynamic_message_suffix,
        reasoning_content=reasoning_content,
        requires_response=requires_response,
        tool_calls=tool_calls,
        tool_call_meta=tool_call_meta,
        tool_call_id=msg.tool_call_id if isinstance(msg, ToolResultMessage) else None,
        embedded_messages=extract_tool_embedded_messages(msg) if isinstance(msg, ToolResultMessage) else None,
        is_error=msg.is_error if isinstance(msg, ToolResultMessage) else None,
        metrics=metrics,
        is_system_status=is_system_status,
    )


# ---------------------------------------------------------------------------
# BaseAgentLoop — 最基础 Agent 循环抽象基类
# ---------------------------------------------------------------------------

class BaseAgentLoop(ABC):
    """所有 Agent 循环的最基础抽象基类。

    子类必须实现：
    - _get_sink() → IAgentSink

    可选覆盖：
    - schedule_inbox_processing() → None
    """

    def __init__(
        self,
        app: Application,
        session_id: str
        ) -> None:
        self.session_id: str = session_id
        self.app: Application = app
        self._inbox: Inbox = Inbox(app.get_system(IRuntimeSystem))
        self._cancel_event: asyncio.Event = asyncio.Event()
        self._disgust_event: asyncio.Event = asyncio.Event()
        self._message_hooks_cache: list[MessageHookDefinition] | None = None
        self._history: History = History()
        # 导出身份与变更代际只存在于内存，不改变 History 存储格式。
        self._session_export_instance_id = uuid.uuid4().hex
        self._session_export_epoch = 0
        self._session_store: SessionStore | None = None
        self._history_failure: HistoryPersistenceError | None = None
        self._token_record: TokenUsageRecord = TokenUsageRecord()
        self._token_record_loaded = False
        # gateway SessionManager 引用（由 server 层注入，用于旋转/归档）；
        # 仅主会话 loop 使用，子 Agent loop 保持 None
        self._session_manager: ISessionManager | None = None
        # 活跃 LLM 配置覆盖（前端切换后设置，None 表示使用启动配置）
        self._active_llm_profile: LLMProfile | None = None
        # 处理中标志：子类在 process_message 主体内置位/复位；
        # 供 /regenerate 端点做并发防护（is_processing）查询
        self._processing: bool = False
        # 主会话活动快照只描述当前进程内运行状态，不进入 History 或持久化。
        self._main_session_activity: MainSessionActivitySnapshot | None = None
        self._main_session_activity_revision: int = 0
        # SP-4: 轮次互斥锁统一上移（原 ParentAgentLoop 私有）；会话消息队列设施（子类构造赋值）
        self._process_lock: asyncio.Lock = asyncio.Lock()
        self._message_queue: SessionMessageQueue | None = None
        # SP-5 D2：轮次后编排放 loop——由 MessageRouter 在 handle_user_message 注册，
        # run_pending_round 锁外末尾调用，完成 WS 重映射/token 推送/进化触发。
        self._on_round_done: Callable[[Any], Awaitable[None]] | None = None
        # 角色名 → 当前回复轮次 ID；只在 loop 的事件循环中变更。
        self._agentspace_round_ids: dict[str, str] = {}
        # 会话级已加载工具集名称集合
        self._loaded_toolsets: set[str] = set()

    def begin_agentspace_round(self, character_name: str) -> str:
        """开始一个 Agent 回复轮次并返回唯一 round_id。"""
        if character_name in self._agentspace_round_ids:
            raise RuntimeError(
                f"Agentspace round already active for {character_name!r}"
            )
        round_id = uuid.uuid4().hex
        self._agentspace_round_ids[character_name] = round_id
        return round_id

    def current_agentspace_round(self, character_name: str) -> str:
        """返回角色当前回复轮次；无活动轮次时拒绝无锁工具访问。"""
        try:
            return self._agentspace_round_ids[character_name]
        except KeyError as exc:
            raise RuntimeError(
                f"No active Agentspace round for {character_name!r}"
            ) from exc

    def end_agentspace_round(
        self,
        character_name: str,
        round_id: str
        ) -> None:
        """仅释放匹配轮次持有的路径锁；重复调用幂等。"""
        current = self._agentspace_round_ids.get(character_name)
        if current is None:
            return
        if current != round_id:
            logger.warning(
                "Ignored mismatched Agentspace round release | character=%s current=%s requested=%s",
                character_name,
                current,
                round_id,
            )
            return
        try:
            self.app.get_system(IAgentspaceService).release_agent_access(round_id)
        finally:
            if self._agentspace_round_ids.get(character_name) == round_id:
                self._agentspace_round_ids.pop(character_name, None)

    def set_on_round_done(self, cb: Callable[[Any], Awaitable[None]] | None) -> None:
        """注册轮次后回调（幂等覆盖；None 清除）。

        由 MessageRouter.handle_user_message 在每次 WS 消息入队前调用。
        """
        self._on_round_done = cb

    def get_on_round_done(self) -> Callable[[Any], Awaitable[None]] | None:
        return self._on_round_done

    @property
    def history_store_dir(self) -> Path | None:
        """统一返回当前 loop 的 session 持久化根目录。"""
        return self._session_store.base_dir if self._session_store else None

    @property
    def session_store(self) -> "SessionStore | None":
        """返回当前 loop 的 session 持久化存储（未配置时为 None）。"""
        return self._session_store

    @property
    def max_tool_turns(self) -> int:
        """读取服务端全局工具循环上限，不在Loop中缓存配置。"""
        return self.app.get_system(IRuntimeSystem).max_tool_turns

    def set_profile(self, profile: LLMProfile | None) -> None:
        """Commit a root selection without changing any in-flight request."""
        store = self.app.get_system(ILLMProfileStore)
        with store.locked():
            if profile is not None and store.get_profile(profile.name) is not profile:
                raise ValueError("Selected Profile does not belong to the current root")
            if self._session_store is not None:
                self._session_store.write_active_profile_name(
                    self.session_id, profile.name if profile is not None else "",
                )
            self._active_llm_profile = profile

    def capture_active_llm_profile(self) -> LLMProfile | None:
        """Capture the latest committed selection and its complete reference graph."""
        store = self.app.get_system(ILLMProfileStore)
        with store.locked():
            profile = self._active_llm_profile
            return None if profile is None else store.snapshot_profile(profile)

    @property
    def active_llm_profile(self) -> LLMProfile | None:
        """返回当前活跃的 LLM 配置（前端切换后），未切换时返回 None。"""
        return self._active_llm_profile

    def set_session_manager(self, manager: ISessionManager) -> None:
        """注入 gateway SessionManager，用于旋转/归档等操作。"""
        self._session_manager = manager

    @property
    def session_manager(self) -> ISessionManager | None:
        """返回当前 loop 关联的 gateway SessionManager（未注入时为 None）。"""
        return self._session_manager

    @property
    def inbox(self) -> Inbox:
        """公开的收件箱访问器，供 CronRouter 等外部组件投递消息。"""
        return self._inbox

    # -- 抽象方法 ---------------------------------------------------------

    @abstractmethod
    def get_sink(self) -> IAgentSink:
        """返回当前 loop 的 IAgentSink 实例。"""
        ...

    @property
    @abstractmethod
    def current_character_agent(self) -> str:
        """返回当前 loop 对应的 agent 角色名，用于 History 视图过滤。"""
        ...

    @property
    @abstractmethod
    def user_character_name(self) -> str:
        """返回当前 loop 的"用户"角色名：向本 loop 发消息的发出者角色名。

        主会话里是真正的 end-user；子会话里是其"父 Agent"当前角色名。
        """
        ...

    @abstractmethod
    async def append_user_message(
        self,
        content: Any,
        *,
        display_content: Any | None = None,
        **kwargs: Any
        ) -> int:
        """把用户消息加入本 loop 的历史/状态，返回其在持久化历史中的 index。

        Args:
            content: 实际存入历史供 LLM 消费的内容。
            display_content: 回显给前端显示的内容；默认与 content 相同。

        各具体 loop 自行决定存储方式；gateway 在收到 user_message 后调用此方法
        获取 index，再通过 sink 把带 character_name 的消息回显给前端。
        """
        ...

    @abstractmethod
    async def process_message(
        self,
        user_message: MessageContent,
        *,
        skip_append: bool = False,
        character_name: str = USER_CHARACTER_NAME,
        **kwargs
        ) -> str:
        """处理一条用户消息，返回助手的回复文本。

        由 gateway 在收到来自前端的 user_message 后调用。
        各具体 loop 自行实现消息处理逻辑（ParentAgentLoop 的 tool loop、
        MultiAgentLoop 的级联对话等）。
        """
        ...

    # -- 收件箱处理 -------------------------------------------------------

    def schedule_inbox_processing(self) -> None:
        """提示 loop 尽快处理 inbox 中的待处理消息。

        默认空实现；需要即时消费 inbox 的 loop（如 ParentAgentLoop）可覆盖。
        """
        pass

    def _flush_inbox(self) -> list[InboxMessage]:
        """取出并返回所有待处理的收件箱消息。

        子类可重写以处理特定类型的消息。
        """
        return [delivery.payload for delivery in self._inbox.pending_deliveries()]

    # -- 取消控制 ---------------------------------------------------------

    def interrupt(self) -> None:
        """请求停止当前循环。"""
        logger.info("Interrupt requested | session=%s", self.session_id)
        if self._message_queue is not None:
            self._message_queue.cancel_loop_continuations()
        self._cancel_event.set()

    @property
    def cancel_event(self) -> asyncio.Event:
        """只读返回取消事件，供外部流式消费者检查中断状态。"""
        return self._cancel_event

    def is_interrupted(self) -> bool:
        """返回 True 表示存在活跃的中断请求。"""
        return self._cancel_event.is_set()

    # -- 厌恶控制 ---------------------------------------------------------

    def disgust(self) -> None:
        """请求厌恶模式：不中断 LLM 生成，但后续所有工具调用返回厌恶错误。"""
        logger.info("Disgust requested | session=%s", self.session_id)
        self._disgust_event.set()

    def is_disgusted(self) -> bool:
        """返回 True 表示存在活跃的厌恶请求。"""
        return self._disgust_event.is_set()

    async def _check_cancel(self) -> bool:
        """检查取消事件，已中断则返回 True。"""
        return self._cancel_event.is_set()

    # -- 工具集加载状态（所有 loop 共享）-----------------------------------

    def get_tool_availability_scope(self) -> ToolAvailability:
        """返回当前 loop 的工具可用性 scope。

        子类覆写此方法返回具体的 ToolAvailability（MAIN / SUBAGENT /
        MULTI_AGENT / TASKAGENT）。默认返回 EVERY。
        """
        return ToolAvailability.EVERY

    def get_loaded_toolsets(self) -> set[str]:
        """返回当前会话已加载的工具集名称集合。"""
        return set(self._loaded_toolsets)

    def is_toolset_loaded(self, toolset_name: str) -> bool:
        """检查工具集是否已加载。"""
        return toolset_name in self._loaded_toolsets

    def load_toolsets(self, toolset_names: list[str]) -> list[str]:
        """加载工具集，持久化并返回新加载的工具集名称列表。

        幂等：已加载的工具集不重复加载。core 始终在集合中。
        """
        newly_loaded: list[str] = []
        for name in toolset_names:
            if name not in self._loaded_toolsets:
                self._loaded_toolsets.add(name)
                newly_loaded.append(name)
        if newly_loaded:
            self._persist_loaded_toolsets()
        return newly_loaded

    def _persist_loaded_toolsets(self) -> None:
        """持久化当前已加载工具集到 SessionStore。"""
        if self._session_store is not None:
            self._session_store.write_loaded_toolsets(
                self.session_id, sorted(self._loaded_toolsets),
            )

    def _restore_loaded_toolsets(self) -> None:
        """从 SessionStore 恢复已加载工具集；无 SessionStore 时仅加载 core。"""
        from abstract.tools.registry import DEFAULT_LOADED_TOOLSET
        if self._session_store is not None:
            names = self._session_store.read_loaded_toolsets(self.session_id)
            self._loaded_toolsets = set(names)
        else:
            self._loaded_toolsets = {DEFAULT_LOADED_TOOLSET}

    def is_primary_agent(self, character_name: str) -> bool:
        """Private sub-sessions never inherit main-session management authority."""
        return False

    def filter_tools_for_actor(self, definitions: list[dict], character_name: str) -> list[dict]:
        registry = self.app.get_system(IToolRegistry)
        result = []
        for definition in definitions:
            tool = registry.get_tool((definition.get("function") or {}).get("name", ""))
            if tool is None or not tool.main_agent_only or self.is_primary_agent(character_name):
                result.append(definition)
        return result

    def is_tool_turn_limit_reached(self, turn_count: int) -> bool:
        if isinstance(self, IMainSessionLoop):
            if self.app.get_system(ISessionManager).goals.is_running(self.session_id):
                return False
        return turn_count >= self.max_tool_turns

    def prepare_goal_inputs(self, items: list[InputDelivery[QueuedMessage]]) -> bool:
        from entity.constant.session_goals import GOAL_STALE_INPUT_MESSAGE
        valid = True
        for delivery in items:
            ticket = delivery.payload.goal_ticket
            if ticket is not None:
                if len(items) != 1:
                    raise LifecycleFailure("Goal inputs require an isolated batch")
                if not self.app.get_system(ISessionManager).goals.accepts_ticket(self.session_id, ticket):
                    delivery.payload.content = GOAL_STALE_INPUT_MESSAGE
                    valid = False
        return valid

    def fail_active_goal(self, reason: str) -> None:
        if isinstance(self, IMainSessionLoop):
            from entity.constant.session_goals import GOAL_NOTE_MAX_CHARS
            self.app.get_system(ISessionManager).goals.end_for_loop_failure(
                self.session_id, self.get_session_export_guard()[0], reason=reason[:GOAL_NOTE_MAX_CHARS],
            )

    def _get_effective_tool_definitions(self) -> list[dict]:
        """根据当前 Loop 的 scope 和会话已加载工具集，计算有效工具 schema 列表。

        子类通过 get_tool_availability_scope() 返回当前 Loop 的 ToolAvailability。
        """
        from system.application import Application
        tool_registry = Application.current().get_system(IToolRegistry)
        scope = self.get_tool_availability_scope()
        return tool_registry.get_definitions_for_loaded_toolsets(
            scope=scope,
            loaded_toolsets=self._loaded_toolsets,
        )

    # -- token 追踪（所有 loop 共享，可被子类覆盖）-------------------------

    def _ensure_token_record_loaded(self) -> None:
        """首次访问时从磁盘恢复 token 使用记录（幂等）。"""
        if self._token_record_loaded:
            return
        if self._session_store is not None:
            self._token_record = self._session_store.read_token_usage(self.session_id)
        self._token_record_loaded = True

    def _get_usage_character_names(self) -> tuple[str, ...]:
        return (self.current_character_agent,)

    def get_usage_snapshot(self) -> TokenUsageRecord:
        """Return an isolated snapshot without persisting roster-only projections."""
        self._ensure_token_record_loaded()
        snapshot = self._token_record.model_copy(deep=True)
        for name in self._get_usage_character_names():
            snapshot.agents.setdefault(name, None)
        return snapshot

    def get_token_usage(self) -> int:
        self._ensure_token_record_loaded()
        return self._token_record.token_usage

    def get_context_tokens(self, character_name: str | None = None) -> int:
        self._ensure_token_record_loaded()
        name = character_name if character_name is not None else (
            self.primary_agent_name if isinstance(self, IMainSessionLoop) else self.current_character_agent
        )
        context = self._token_record.agents.get(name)
        return context.prompt_tokens if context is not None else 0

    def record_request_usage(
        self, *, session_id: str, character_name: str, usage: Usage, profile: LLMProfile,
    ) -> None:
        """Commit exactly one complete response using its fixed request identity."""
        self._ensure_token_record_loaded()
        if session_id != self.session_id:
            raise LifecycleFailure("Request usage belongs to a different session")
        try:
            agents = self.get_usage_snapshot().agents
            agents[character_name] = AgentContextUsage(
                prompt_tokens=usage.prompt_tokens,
                max_context_tokens=profile.max_context_tokens,
                model=profile.model,
            )
            candidate = TokenUsageRecord(
                revision=self._token_record.revision + 1,
                token_usage=self._token_record.token_usage + usage.total_tokens,
                agents=agents,
            )
        except Exception as exc:
            raise TokenUsageStorageError(session_id, "write", exc) from exc
        if self._session_store is not None:
            self._session_store.write_token_usage(session_id, candidate)
        self._token_record = candidate

    def reset_context_tokens(self) -> None:
        """Invalidate measurements while keeping consumption and revision monotonic."""
        self._ensure_token_record_loaded()
        try:
            candidate = TokenUsageRecord(
                revision=self._token_record.revision + 1,
                token_usage=self._token_record.token_usage,
                agents=dict.fromkeys(self.get_usage_snapshot().agents),
            )
        except Exception as exc:
            raise TokenUsageStorageError(self.session_id, "write", exc) from exc
        if self._session_store is not None:
            self._session_store.write_token_usage(self.session_id, candidate)
        self._token_record = candidate

    def adopt_token_usage(self, record: TokenUsageRecord) -> None:
        """Adopt settled same-session usage without sharing mutable state or saving early."""
        self._token_record = TokenUsageRecord.model_validate(record).model_copy(deep=True)
        self._token_record_loaded = True

    def handoff_token_usage(self, old_sid: str, new_sid: str) -> None:
        """把当前用量原样封存到来源会话，再为延续会话换上独立的空记录。

        不得就地清零来源记录。清零后的同一次写盘会把来源会话的上下文用量写成 0。
        """
        if old_sid == new_sid:
            raise ValueError("Token usage handoff requires two distinct sessions")
        self._persist_token_usage(old_sid)
        candidate = TokenUsageRecord()
        if self._session_store is not None:
            self._session_store.write_token_usage(new_sid, candidate)
        self._token_record = candidate
        self._token_record_loaded = True

    async def _push_usage_update(self, session_id: str) -> None:
        """推送 token 消耗到前端。"""
        snapshot = self.get_usage_snapshot()
        await self.get_sink().emit_usage_update(session_id, snapshot)

    def _persist_token_usage(self, session_id: str) -> None:
        self._ensure_token_record_loaded()
        if self._session_store is None:
            return
        self._session_store.write_token_usage(session_id, self._token_record)

    # -- 持久化（所有 loop 共享）-------------------------------------------

    @property
    def history(self) -> History:
        """返回当前 loop 的 History 实例（只读访问）。"""
        return self._history

    def get_resource_session_id(self) -> str:
        return self.session_id

    def get_mod_context_characters(self) -> tuple[str, ...]:
        return (self.current_character_agent,)

    async def prepare_mod_context(self) -> None:
        from abstract.mods.loader import discover_mods
        from entry.mod_context import prepare_mod_replacements
        from system.mods import get_mods_root, build_mod_render_context

        snapshot = tuple(self._history.iter_messages())
        if not any(message.role == Role.USER and not message.mod_keywords_processed for message in snapshot):
            return
        runtime = self.app.get_system(IRuntimeSystem)
        runtime.require_running()
        if self.is_interrupted():
            raise asyncio.CancelledError
        original_history = self._history
        root = get_mods_root()
        replacements = prepare_mod_replacements(
            snapshot, root=root, catalog=discover_mods(root),
            render_context=build_mod_render_context(runtime.context, self.get_resource_session_id()),
            characters=self.get_mod_context_characters(),
        )
        current_messages = tuple(self._history.iter_messages())
        if (self._history is not original_history or len(current_messages) != len(snapshot)
                or any(current is not previous for current, previous in zip(current_messages, snapshot))):
            raise RuntimeError("History changed during mod preparation")
        candidate_messages = list(snapshot)
        for item in replacements:
            if self._history.get_message(item.index) is not item.original:
                raise RuntimeError("Mod preparation message identity changed")
            candidate_messages[item.index] = item.replacement
        candidate = self._history.model_copy(update={"messages": candidate_messages})
        candidate.update_last_user_message()
        if self._session_store is not None:
            self._persist_history_value(self.session_id, candidate)
        for item in replacements:
            self._history.set_message(item.index, item.replacement)
        if any(len(item.replacement.mod_fixators) > len(item.original.mod_fixators) for item in replacements):
            await self.get_sink().emit_history_updated(self.session_id)

    def set_session_id(self, session_id: str) -> None:
        """设置当前 loop 的 session ID（供 gateway 层旋转/替换 loop 时使用）。"""
        if self.session_id != session_id:
            self._session_export_epoch += 1
        self.session_id = session_id

    def _persist_history_value(
        self,
        session_id: str,
        history: History
        ) -> None:
        """严格保存指定候选；失败遵守当前 History 生命周期责任。"""
        if self._history_failure is not None:
            raise self._history_failure
        if self._session_store is None:
            raise LifecycleFailure("History submission requires a session store")
        try:
            self._session_store.write_history(session_id, history)
            self._session_export_epoch += 1
        except HistoryPersistenceError as error:
            self._history_failure = error
            self.app.get_system(IRuntimeSystem).record_failure(error)
            raise

    def get_session_export_guard(self) -> tuple[str, int]:
        """导出请求只通过公开接口取得进程内身份与提交代际。"""
        return self._session_export_instance_id, self._session_export_epoch

    async def capture_session_export_source(self) -> "SessionExportHistorySource":
        """协作复制完整 History；不写盘、不补媒体身份、不等待回复锁。"""
        from entity.constant import SESSION_EXPORT_MAX_MESSAGES
        from entity.puretype_after import SessionExportHistorySource
        from entity.error import (
            SessionExportBusyError,
            SessionExportChangedError,
            SessionExportLimitError,
        )
        from entry.session_export import capture_export_messages

        guard = self.get_session_export_guard()
        session_id = self.session_id
        history = self._history

        def assert_unchanged() -> None:
            if self._history_failure is not None:
                raise self._history_failure
            self.app.get_system(IRuntimeSystem).require_running()
            if (self.get_session_export_guard() != guard or self.session_id != session_id
                    or self._history is not history):
                actual_guard = self.get_session_export_guard()
                logger.warning(
                    "session export source changed session=%s reason=guard_or_history expected_instance=%s expected_epoch=%s actual_instance=%s actual_epoch=%s session_matches=%s history_same=%s",
                    session_id, guard[0], guard[1], actual_guard[0], actual_guard[1],
                    self.session_id == session_id, self._history is history,
                )
                raise SessionExportChangedError()
            if self.is_active() or (
                self._message_queue is not None and self._message_queue.pending_deliveries()
            ):
                raise SessionExportBusyError()

        assert_unchanged()
        if history.count > SESSION_EXPORT_MAX_MESSAGES:
            raise SessionExportLimitError("History message limit exceeded")
        messages = await capture_export_messages(tuple(history.iter_messages()), assert_unchanged)
        return SessionExportHistorySource(
            loop_instance_id=guard[0], export_epoch=guard[1],
            history_count=len(messages), fallback_character=self.current_character_agent,
            messages=messages,
        )

    def save_history(self, session_id: str) -> None:
        """保存正式 History；子会话无存储时仍不增加持久化。"""
        if self._history_failure is not None:
            raise self._history_failure
        if self._session_store is None:
            return
        ensure_history_media_identity(self._history)
        self._persist_history_value(session_id, self._history)

    def ensure_media_identity(self) -> None:
        """旧身份补齐必须保存成功后才能参与控制或模型请求。"""
        if self._history_failure is not None:
            raise self._history_failure
        if ensure_history_media_identity(self._history):
            self._persist_history_value(self.session_id, self._history)

    def get_session_media_count(self) -> int:
        """Return the number of media instances without mutating History."""
        return count_history_media(self._history)

    def get_session_media(
        self,
        *,
        offset: int,
        limit: int,
        editable: bool
        ) -> SessionMediaListResponse:
        self.ensure_media_identity()
        return project_history_media(
            self._history, self.session_id, offset=offset, limit=limit, editable=editable,
        )

    def get_session_media_block(self, media_id: str) -> MediaBlock:
        self.ensure_media_identity()
        return find_history_media(self._history, media_id).block.model_copy()

    def set_session_media_enabled(
        self,
        media_id: str,
        send_multimodal: bool,
        expected_send_multimodal: bool
        ) -> SessionMediaUpdateResponse:
        """候选先写盘，再修改原实例；不等待完整回复的处理锁。"""
        self.ensure_media_identity()
        occurrence = find_history_media(self._history, media_id)
        block = occurrence.block
        if block.send_multimodal != send_multimodal:
            if block.send_multimodal != expected_send_multimodal:
                raise HistoryMediaConflictError("Media sending state changed; refresh before retrying")
            replacement = block.model_copy(update={"send_multimodal": send_multimodal})
            candidate = build_media_history_candidate(self._history, occurrence, replacement)
            self._persist_history_value(self.session_id, candidate)
            block.send_multimodal = send_multimodal
        return SessionMediaUpdateResponse(
            session_id=self.session_id, item=project_media_item(occurrence),
        )

    def commit_media_description(
        self,
        expected_session_id: str,
        expected_history: History,
        media_id: str,
        description: str
        ) -> bool:
        """迟到结果只改现存实例缓存，绝不覆盖请求期间修改的发送开关。"""
        if not description.strip():
            raise ValueError("A verified media description must not be empty")
        if self.session_id != expected_session_id or self._history is not expected_history:
            return False
        self.ensure_media_identity()
        try:
            occurrence = find_history_media(self._history, media_id)
        except HistoryMediaNotFoundError:
            return False
        block = occurrence.block
        if block.forward_result_verified and block.forward_result_content and block.forward_result_content.strip():
            return False
        replacement = block.model_copy(update={
            "forward_result_content": description,
            "forward_result_verified": True,
        })
        candidate = build_media_history_candidate(self._history, occurrence, replacement)
        self._persist_history_value(self.session_id, candidate)
        block.forward_result_content = description
        block.forward_result_verified = True
        return True


    def store_tool_result(self, prepared: PreparedToolResult) -> int:
        """同步提交真实消息及输入预订；保存成功后才允许工具专属后处理。"""
        if self._history_failure is not None:
            prepared.abort()
            raise self._history_failure
        if self._session_store is None:
            prepared.abort()
            raise LifecycleFailure("Main session tool result requires a History store")
        try:
            index = self._history.add_message(prepared.message)
            prepared.mark_appended(index)
            self.save_history(self.session_id)
            prepared.mark_persisted()
        except BaseException:
            prepared.abort()
            raise
        if prepared.execution is not None:
            prepared.execution.history_index = index
            prepared.execution.result_message = prepared.message
        return index

    def complete_unexecuted_tool_calls(
        self,
        accepted_tool_calls: list[ToolCallRequest],
        executed_tool_call_ids: set[str],
        character_name: str,
        phase: str
        ) -> None:
        """Pair accepted declarations only, preserving each Loop's storage policy."""
        from entry.tool_pairing import collect_unexecuted_tool_results
        from entry.tool_post_dispatch import PreparedToolResult

        for message in collect_unexecuted_tool_results(
            self.history, accepted_tool_calls, executed_tool_call_ids, character_name, phase,
        ):
            self.store_tool_result(PreparedToolResult(message=message))

    def _remove_last_user_message(self, session_id: str) -> None:
        """移除 History 中最后一条 user 消息并持久化。"""
        if self._history.count > 0:
            last_msg = self._history.get_message(self._history.count - 1)
            if last_msg.role == Role.USER:
                self._history.remove_last_message()
        self.save_history(session_id)

    def append_assistant_text(
        self,
        text: str,
        *,
        session_id: str | None = None
        ) -> int:
        """将一段 assistant 文本作为 CharacterConversationMessage 追加到历史并持久化。

        供 gateway 层与 loop 内错误/取消/超限等路径统一使用，确保「凡以 assistant
        气泡显示的内容必进历史」（D6 不变量）。返回新消息的索引。
        """
        sid = session_id or self.session_id
        message = CharacterConversationMessage(
            role=Role.ASSISTANT,
            character_name=self.current_character_agent,
            content=text,
        )
        index = self._history.add_message(message)
        self.save_history(sid)
        return index

    def append_system_status(
        self,
        text: str,
        *,
        session_id: str | None = None
        ) -> int:
        """将系统状态消息作为 SystemStatusMessage 追加到历史并持久化。

        SystemStatusMessage 对 LLM 不可见（is_visible_to 返回 False），
        但存储在 History 中，前端可通过 get_session_messages 看到。
        用于替代中断/错误场景下的 append_assistant_text，避免污染 LLM 上下文。

        返回新消息的索引。
        """
        from entity.messages import SystemStatusMessage
        sid = session_id or self.session_id
        message = SystemStatusMessage(
            role=Role.SYSTEM,
            content=text,
        )
        index = self._history.add_message(message)
        self.save_history(sid)
        return index

    async def report_context_limit_rotation_blocked(
        self,
        session_id: str,
        error: Exception
        ) -> None:
        """持久化并推送上下文超限旋转失败状态。"""
        self.fail_active_goal(f"Context continuation failed: {error}")
        from entity.constant import CONTEXT_LIMIT_METADATA_FAILURE_STATUS

        logger.error(
            "Context-limit rotation blocked by metadata failure | session=%s error=%s",
            session_id,
            error,
            exc_info=(type(error), error, error.__traceback__),
        )
        status_text = CONTEXT_LIMIT_METADATA_FAILURE_STATUS
        from entity.error import MetadataGenerationError
        from entity.error import SessionVariableError
        if isinstance(error, MetadataGenerationError) and isinstance(error.__cause__, SessionVariableError):
            # 变量继承拒绝必须把脱敏逻辑路径与修复指引交给用户，不能仅写日志。
            status_text = f"{status_text}\n{error}"
        self.append_system_status(
            status_text,
            session_id=session_id,
        )
        await self.get_sink().emit_system_message(
            session_id,
            status_text,
        )

    def clear_session(self) -> None:
        """清理当前 session 的持久化数据。"""
        logger.info("Clearing session | session=%s", self.session_id)
        if self._session_store is None:
            return
        session_path = self._session_store.session_dir(self.session_id)
        filesystem = self.app.get_system(IFileSystem)
        if filesystem.exists(session_path):
            filesystem.rmtree(str(session_path), ignore_errors=True)
            logger.info("Cleared persisted data for session %s", self.session_id)

    def freeze_inputs(self) -> None:
        """封闭主会话新输入；已经接受的队列记录仍可由关闭刷新处理。"""
        if self._message_queue is not None:
            self._message_queue.freeze_inputs()

    def build_queued_message(self, item: QueuedMessage) -> CharacterConversationMessage:
        """主会话子类构造消息；不执行模型或在构造时追加History。"""
        raise NotImplementedError("Only main session loops construct queued input messages")

    async def _commit_input_deliveries(self, items: list[InputDelivery[QueuedMessage]]) -> None:
        queue = self._message_queue
        if queue is None or self._session_store is None:
            raise LifecycleFailure("Main session input requires a queue and History store")
        if self._history_failure is not None:
            raise self._history_failure
        for delivery in items:
            if delivery.state is InputDeliveryState.PERSISTED:
                continue
            if delivery.state is InputDeliveryState.APPENDED:
                # APPENDED的前次保存失败不能重新保存或重复追加。
                raise LifecycleFailure("Unconfirmed History append cannot be replayed")
            message = self.build_queued_message(delivery.payload)
            index = self._history.add_message(message)
            queue.mark_appended(delivery, index)
            self.save_history(self.session_id)
            queue.mark_persisted([delivery])
            # 保存确认先于任何网络await；取消回显不会重放输入。
            await self.get_sink().emit_user_message(
                self.session_id, delivery.payload.content, message.character_name, index,
                visible_characters=message.visible_characters,
                response_characters=message.response_characters,
                client_message_id=delivery.payload.client_message_id,
                message_suffix=message.message_suffix,
                dynamic_message_suffix=message.dynamic_message_suffix,
            )

    async def flush_shutdown_inputs(
        self, items: list[InputDelivery[QueuedMessage]],
    ) -> ShutdownInputReport:
        """所有写任务退出后，在处理锁内复用消息构造与提交，不准备模型。"""
        async with self._process_lock:
            await self._commit_input_deliveries(items)
        queue = self._message_queue
        if queue is None:
            raise LifecycleFailure("Main session input queue is missing")
        return queue.shutdown_report()

    async def flush_pending_inputs(self) -> ShutdownInputReport:
        queue = self._message_queue
        if queue is None:
            return ShutdownInputReport()
        self.freeze_inputs()
        items = queue.reserve_shutdown()
        try:
            return await self.flush_shutdown_inputs(items)
        finally:
            queue.release_shutdown(items)

    @property
    def message_queue(self) -> "SessionMessageQueue | None":
        """返回主会话消息队列的只读引用。"""
        return self._message_queue

    def stop_message_queue(self) -> None:
        """停止本会话的消息队列消费者。"""
        if self._message_queue is not None:
            self._message_queue.stop()

    def mark_queue_stopped(self) -> None:
        """标记队列停止但不取消 consumer task（用于 replace_loop 延迟拆卸）。

        与 stop_message_queue() 的区别：不调用 consumer_task.cancel()，
        让当前 run_pending_round 自然完成后再退出 _consume_loop。
        """
        if self._message_queue is not None:
            self._message_queue.mark_stopped()

    def get_session_messages(self) -> list[SessionMessageEntry]:
        """返回前端展示所需的消息列表，包含多 agent 元数据。"""
        fallback = self.current_character_agent
        # 从 SessionStore 读取持久化的 metrics
        metrics_map: dict[str, dict[str, Any]] = {}
        if self._session_store is not None:
            try:
                metrics_map = self._session_store.read_message_metrics(self.session_id)
            except Exception:
                logger.warning(
                    "Failed to read message metrics for session=%s",
                    self.session_id, exc_info=True,
                )
        result: list[SessionMessageEntry] = []
        for index, msg in enumerate(self._history.iter_messages()):
            m_data = metrics_map.get(str(index))
            m = MessageMetrics.model_validate(m_data) if m_data else None
            result.append(
                _serialize_message_entry(msg, index, fallback_character=fallback, metrics=m)
            )
        return result

    def get_session_history_skeleton(
        self, start_index: int = 0,
    ) -> SessionHistorySkeletonResponse:
        """返回从 History 索引开始的全历史骨架后缀。"""
        from entry.history_projection import project_history_skeleton

        messages = list(self._history.iter_messages())
        history_count = len(messages)
        if start_index < 0 or start_index > history_count:
            raise ValueError("start_index out of range")
        rows = project_history_skeleton(
            messages,
            self.current_character_agent,
            start_index=start_index,
        )
        return SessionHistorySkeletonResponse(
            session_id=self.session_id,
            start_index=start_index,
            history_count=history_count,
            row_count=len(rows),
            rows=rows,
        )

    def get_session_history_page(
        self,
        start_index: int,
        limit: int
        ) -> SessionHistoryPageResponse:
        """按 History 索引范围返回完整前端内容行。"""
        from entry.history_projection import project_history_content_rows

        messages = list(self._history.iter_messages())
        history_count = len(messages)
        if start_index < 0:
            raise ValueError("start_index must be >= 0")
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if start_index >= history_count:
            return SessionHistoryPageResponse(
                session_id=self.session_id,
                start_index=start_index,
                end_index=start_index,
                history_count=history_count,
                rows=[],
            )

        end_index = min(history_count, start_index + limit)
        metrics_map: dict[int, MessageMetrics] = {}
        if self._session_store is not None:
            try:
                raw_metrics_map = self._session_store.read_message_metrics(self.session_id)
                for raw_index, raw_metrics in raw_metrics_map.items():
                    try:
                        metrics_map[int(raw_index)] = MessageMetrics.model_validate(raw_metrics)
                    except (TypeError, ValueError):
                        logger.warning(
                            "Invalid message metrics index=%s for session=%s",
                            raw_index, self.session_id,
                        )
            except Exception:
                logger.warning(
                    "Failed to read message metrics for session=%s",
                    self.session_id,
                    exc_info=True,
                )
        rows = project_history_content_rows(
            messages,
            start_index,
            end_index,
            self.current_character_agent,
            metrics_map,
        )
        return SessionHistoryPageResponse(
            session_id=self.session_id,
            start_index=start_index,
            end_index=end_index,
            history_count=history_count,
            rows=rows,
        )

    def get_session_history_resources(self) -> SessionHistoryResourcesResponse:
        """返回完整 History 的图片与下载资源索引。"""
        from entry.history_projection import project_history_resources

        return project_history_resources(
            list(self._history.iter_messages()), self.session_id,
        )

    def edit_session_message(
        self,
        index: int,
        content: str | list[dict[str, Any]] | None = None,
        visible_characters: list[str] | None = None
        ) -> SessionMessageEditResult:
        logger.info("Edit message | session=%s index=%d", self.session_id, index)
        if index < 0:
            logger.warning("Edit message fail | session=%s error=invalid index", self.session_id)
            return SessionMessageEditResult(
                updated=False,
                session_id=self.session_id,
                error="invalid message index",
            )
        if index >= self._history.count:
            logger.warning("Edit message fail | session=%s index=%d error=out of range", self.session_id, index)
            return SessionMessageEditResult(
                updated=False,
                session_id=self.session_id,
                error="message index out of range",
            )
        msg = self._history.get_message(index)
        if not isinstance(msg, CharacterConversationMessage):
            logger.warning("Edit message fail | session=%s index=%d error=type not editable", self.session_id, index)
            return SessionMessageEditResult(
                updated=False,
                session_id=self.session_id,
                error="message type not editable",
            )
        updates: dict = {}
        if content is not None:
            if isinstance(content, list):
                replacement_blocks = blocks_from_dicts(content)
                updates["content"] = (
                    reuse_unchanged_media_blocks(msg.content, replacement_blocks)
                    if isinstance(msg.content, list) else replacement_blocks
                )
            else:
                updates["content"] = content
        if visible_characters is not None:
            updates["visible_characters"] = visible_characters
        if msg.role == Role.USER:
            updates["mod_keywords_processed"] = False
        updated_msg = msg.model_copy(update=updates)
        self._history.set_message(index, updated_msg)
        self.save_history(self.session_id)
        self.reset_context_tokens()
        result = SessionMessageEditResult(
            updated=True,
            session_id=self.session_id,
            index=index,
            role=msg.role.value,
            content=content_to_serializable(updated_msg.content),
            visible_characters=visible_characters,
        )
        logger.info("Edit message ok | session=%s index=%d role=%s", self.session_id, index, msg.role.value)
        return result

    def delete_session_messages(self, count: int = 1) -> SessionMessageDeletionResult:
        """删除最后 count 个逻辑轮次的消息（从倒数第 count 条 user 起，覆盖其后所有 tool/assistant）。"""
        logger.info("Delete messages | session=%s count=%d", self.session_id, count)
        if count < 1:
            logger.warning("Delete messages fail | session=%s error=count must be >= 1", self.session_id)
            return SessionMessageDeletionResult(
                deleted=False,
                session_id=self.session_id,
                error="count must be >= 1",
            )
        remove_from = self._history.find_last_user_message_index(count=count)
        if remove_from is None:
            logger.warning("Delete messages fail | session=%s error=no user messages to delete", self.session_id)
            return SessionMessageDeletionResult(
                deleted=False,
                session_id=self.session_id,
                error="no user messages to delete",
            )
        self._history.truncate_to(remove_from)
        self.save_history(self.session_id)
        self.reset_context_tokens()
        logger.info("Delete messages ok | session=%s removed_from=%d remaining=%d", self.session_id, remove_from, self._history.count)
        return SessionMessageDeletionResult(
            deleted=True,
            session_id=self.session_id,
            remaining_count=self._history.count,
        )

    def delete_single_message(self, index: int) -> SessionMessageDeletionResult:
        """删除最后一轮范围内的单条消息（含配对联动清理）。

        校验 index 在最后一条 user 消息之后。
        调用 History.remove_message_with_pairing。
        持久化 save_history。
        """
        logger.info("Delete single message | session=%s index=%d", self.session_id, index)

        # 校验 index 在最后一条 user 消息之后
        last_user_idx = self._history.find_last_user_message_index(count=1)
        if last_user_idx is None:
            logger.warning("Delete single message fail | session=%s error=no user message found", self.session_id)
            return SessionMessageDeletionResult(
                deleted=False,
                session_id=self.session_id,
                error="no user message found",
            )
        if index <= last_user_idx:
            logger.warning("Delete single message fail | session=%s index=%d must be after last user (idx=%d)", self.session_id, index, last_user_idx)
            return SessionMessageDeletionResult(
                deleted=False,
                session_id=self.session_id,
                error="can only delete messages after the last user message",
            )

        # 调用 History 的配对删除
        result = self._history.remove_message_with_pairing(index).model_copy(
            update={"session_id": self.session_id}
        )
        if not result.deleted:
            return result

        # 持久化
        self.save_history(self.session_id)
        self.reset_context_tokens()

        logger.info("Delete single message ok | session=%s removed=%s remaining=%d",
                    self.session_id, result.removed_indices, result.remaining_count)
        return result

    def regenerate_response(self, message_index: int | None = None) -> SessionRegenerateResult:
        """截断到目标 user 消息，刷新其上下文扩展块，返回内容供重新生成。

        NOTE: 双路径解析目标消息——
          - 显式路径（message_index 非 None）：由前端按钮携带所点消息的索引，
            校验 0 <= idx < count 且该处 role == Role.USER。命中精确、不会
            误取 cron/动态端点等非人类 user 消息。失败返回 400 类错误。
          - 兜底路径（message_index 为 None）：旧式无参调用，取
            find_last_user_message_index(count=1)，可能命中非人类 user 消息，
            仅为兼容保留。后续前端全面携带 message_index 后可移除。
        """
        logger.info("Regenerate response | session=%s message_index=%s", self.session_id, message_index)

        # ── 解析目标 user 消息索引 ──
        if message_index is not None:
            # 显式路径
            if message_index < 0 or message_index >= self._history.count:
                logger.warning("Regenerate fail | session=%s index=%s out of range", self.session_id, message_index)
                return SessionRegenerateResult(
                    regenerate=False,
                    session_id=self.session_id,
                    error="message index out of range",
                )
            target_msg = self._history.get_message(message_index)
            if target_msg.role != Role.USER:
                logger.warning("Regenerate fail | session=%s index=%s not a user message", self.session_id, message_index)
                return SessionRegenerateResult(
                    regenerate=False,
                    session_id=self.session_id,
                    error="target message is not a user message",
                )
            last_user_idx = message_index
        else:
            # 兜底路径
            last_user_idx = self._history.find_last_user_message_index(count=1)
            if last_user_idx is None:
                logger.warning("Regenerate fail | session=%s error=no user message found", self.session_id)
                return SessionRegenerateResult(
                    regenerate=False,
                    session_id=self.session_id,
                    error="no user message found",
                )

        last_user_msg = self._history.get_message(last_user_idx)
        last_user_content = content_to_text(last_user_msg.content)

        # ── 截断到目标 user 消息（含）之后 ──
        self._history.truncate_to(last_user_idx + 1)
        self.save_history(self.session_id)
        self.reset_context_tokens()

        # ── 刷新上下文扩展块（重新生成 ≡ 重新发送）──
        # 重新收集 hooks，同时覆写动态块与固定块并持久化
        hooks_context, fixator_context = self._collect_hooks_context()
        if isinstance(last_user_msg, CharacterConversationMessage):
            updated = last_user_msg.model_copy(update={
                "mod_keywords_processed": False,
                "message_suffix": fixator_context or None,
                "dynamic_message_suffix": hooks_context or None,
            })
            self._history.set_message(last_user_idx, updated)
            self.save_history(self.session_id)
            last_user_msg = updated
        else:
            last_user_msg = last_user_msg.model_copy(update={"mod_keywords_processed": False})
            self._history.set_message(last_user_idx, last_user_msg)
            self.save_history(self.session_id)

        result = SessionRegenerateResult(
            regenerate=True,
            session_id=self.session_id,
            last_user_content=last_user_content,
            remaining_count=self._history.count,
            message_index=last_user_idx,
            message_suffix=last_user_msg.get_message_suffix(None),
            dynamic_message_suffix=hooks_context or None,
            visible_characters=(
                last_user_msg.visible_characters
                if isinstance(last_user_msg, CharacterConversationMessage)
                else None
            ),
            response_characters=(
                last_user_msg.response_characters
                if isinstance(last_user_msg, CharacterConversationMessage)
                else None
            ),
        )
        logger.info("Regenerate ok | session=%s index=%d remaining=%d", self.session_id, last_user_idx, self._history.count)
        return result

    def get_tool_resources(self) -> SessionToolResources:
        """返回 session 的可恢复工具副作用资源快照。"""
        if self._session_store is None:
            return SessionToolResources(session_id=self.session_id)
        resources = self._session_store.read_tool_resources(self.session_id)
        return SessionToolResources(
            session_id=self.session_id,
            task_progress=resources.get("task_progress", {}),
        )

    def record_activity_event(
        self,
        kind: ActivityEventKind,
        phase: ActivityEventPhase,
        status: ActivityEventStatus,
        *,
        activity_id: str | None,
        input_sequences: list[int] | None = None,
        stream_id: str | None = None,
        tool_call_id: str | None = None,
        character_name: str | None = None,
        tool_name: str | None = None,
        duration_ms: int | None = None,
        ) -> ActivityEvent:
        draft = ActivityEventDraft(
            kind=kind,
            phase=phase,
            status=status,
            session_id=self.session_id,
            activity_id=activity_id,
            input_sequences=list(input_sequences or []),
            stream_id=stream_id,
            tool_call_id=tool_call_id,
            character_name=character_name,
            tool_name=tool_name,
            duration_ms=duration_ms,
        )
        return self.app.get_system(IRuntimeSystem).record_activity(draft)

    # -- 主会话活动快照 --------------------------------------------------

    def ensure_main_session_activity(
        self,
        source: MainSessionActivitySource,
        *,
        character_name: str | None = None
        ) -> str:
        """创建或复用当前主会话活动；只有 queued 阶段允许合并来源。"""
        current = self._main_session_activity
        if current is not None:
            updates: dict[str, Any] = {}
            if (
                current.phase == MainSessionActivityPhase.queued
                and current.source != source
                and current.source != MainSessionActivitySource.mixed
            ):
                updates["source"] = MainSessionActivitySource.mixed
            if character_name and current.character_name != character_name:
                updates["character_name"] = character_name
            if updates:
                self._main_session_activity_revision += 1
                updates["revision"] = self._main_session_activity_revision
                self._main_session_activity = current.model_copy(update=updates)
            return current.activity_id

        self._session_export_epoch += 1
        self._main_session_activity_revision = 1
        activity_id = uuid.uuid4().hex
        self._main_session_activity = MainSessionActivitySnapshot(
            activity_id=activity_id,
            revision=self._main_session_activity_revision,
            source=source,
            phase=MainSessionActivityPhase.queued,
            character_name=character_name,
        )
        return activity_id

    def set_main_session_activity_phase(
        self,
        activity_id: str,
        phase: MainSessionActivityPhase,
        *,
        stream_id: str | None = None,
        character_name: str | None = None
        ) -> None:
        """更新匹配活动的阶段；None stream_id 明确解除当前流绑定。"""
        current = self._main_session_activity
        if current is None or current.activity_id != activity_id:
            logger.debug(
                "Ignored stale main-session activity update | session=%s requested=%s current=%s",
                self.session_id,
                activity_id,
                current.activity_id if current else None,
            )
            return
        next_character = character_name if character_name is not None else current.character_name
        if (
            current.phase == phase
            and current.stream_id == stream_id
            and current.character_name == next_character
        ):
            return
        self._main_session_activity_revision += 1
        self._main_session_activity = current.model_copy(update={
            "revision": self._main_session_activity_revision,
            "phase": phase,
            "stream_id": stream_id,
            "character_name": next_character,
        })

    def get_main_session_activity(self) -> MainSessionActivitySnapshot | None:
        """返回当前活动的隔离副本，避免外部修改内部状态。"""
        current = self._main_session_activity
        return current.model_copy(deep=True) if current is not None else None

    def finish_main_session_activity(self, activity_id: str) -> None:
        """仅结束匹配活动；旧轮次收尾不能清除后续活动。"""
        current = self._main_session_activity
        if current is None:
            return
        if current.activity_id != activity_id:
            logger.debug(
                "Ignored stale main-session activity finish | session=%s requested=%s current=%s",
                self.session_id,
                activity_id,
                current.activity_id,
            )
            return
        self._main_session_activity = None

    def is_active(self) -> bool:
        """返回用户可见的主会话活跃状态，包含尚未取得处理锁的排队窗口。"""
        return (
            self._main_session_activity is not None or self._processing
            or (self._message_queue is not None and self._message_queue.has_loop_continuation())
        )

    # -- IMainSessionLoop 默认实现 ----------------------------------------

    def pop_session_rotated(self) -> str | None:
        """取出并移除 session 旋转通知。默认返回 None。"""
        return None

    def is_processing(self) -> bool:
        """返回当前是否正在处理消息。

        基类维护 ``self._processing`` 标志，子类应在 ``process_message``
        主体内置位（True）与复位（False）。基类默认实现返回该标志。
        """
        return self._processing

    async def terminate_session(self) -> SessionTerminationResult:
        """终结当前会话。默认返回简单确认。子类可覆盖。"""
        logger.info("Terminating session (base): %s", self.session_id)
        return SessionTerminationResult(terminated=True, session_id=self.session_id)

    async def merge_sessions(self, sources: list[str]) -> SessionMergeResult:
        """基于全部父会话摘要创建延续会话；任一摘要失败则整体失败。"""
        sm = self.session_manager
        if sm is None:
            raise RuntimeError("Session manager is not available for merging")
        if not sources:
            return SessionMergeResult(merged=False, error="sources list is empty")
        if self._session_store is None:
            raise RuntimeError("Session store is not available for merging")

        from entry.agent_support.history_summary import (
            messages_to_text,
            extract_last_rounds,
        )
        from entity.error import SessionMetadataError
        from system.templates import read_template

        summaries: list[tuple[str, str]] = []
        for source_id in sources:
            try:
                summary = await self.app.get_system(ISessionMetadataService).ensure_summary(
                    source_id
                )
            except SessionMetadataError as exc:
                logger.warning(
                    "Session merge blocked by missing summary | source=%s error=%s",
                    source_id,
                    exc,
                )
                return SessionMergeResult(
                    merged=False,
                    sources=sources,
                    error=f"无法为父会话 {source_id} 生成摘要：{exc}",
                )
            summaries.append((source_id, summary))

        if len(summaries) == 1:
            source_id, summary = summaries[0]
            context = (
                read_template("session_inherit.txt")
                .replace("{{old_sid}}", source_id)
                .replace("{{summary}}", summary)
            )
        else:
            joined = "\n\n---\n\n".join(
                f"[Session {source_id}]: {summary}"
                for source_id, summary in summaries
            )
            threshold = self.app.get_system(IRuntimeSystem).context.merge_concat_threshold
            if threshold > 0 and len(joined) > threshold:
                joined = joined[-threshold:]
            context = (
                "This session merges multiple previous sessions. "
                "Here are their summaries:\n\n"
                f"{joined}"
            )

        tail_blocks: list[str] = []
        for source_id in sources:
            try:
                source_history = self._session_store.read_history(source_id)
                if source_history is None or source_history.count == 0:
                    continue
                tail_messages = extract_last_rounds(
                    source_history,
                    rounds=INHERIT_LAST_ROUNDS,
                    include_tool_messages=False,
                )
                if tail_messages:
                    tail_blocks.append(
                        f"### Source session {source_id}\n"
                        + messages_to_text(tail_messages)
                    )
            except Exception:
                logger.exception(
                    "Failed to append tail rounds for source=%s", source_id
                )
        if tail_blocks:
            context += (
                "\n\n## Recent conversation rounds\n"
                + "\n\n---\n\n".join(tail_blocks)
            )

        from entity.error import SessionVariableError, SessionVariableConflictError, SessionVariableCleanupFailure

        variable_service = self.app.get_system(IAgentspaceService).session_variables
        try:
            for source_id in sources:
                if not sm.exists(source_id) or sm.is_session_deleting(source_id):
                    raise SessionVariableConflictError("Source session no longer exists",
                                                       logical_path=variable_service.source_path(source_id))
            inheritance = variable_service.capture_inheritance(sources)
        except SessionVariableError as exc:
            return SessionMergeResult(
                merged=False, sources=sources,
                error=f"Variable inheritance rejected ({exc.code}) at {exc.logical_path or variable_service.source_path(sources[0])}: {exc}. Repair the affected files and retry.",
            )
        new_sid: str | None = None
        try:
            new_sid = sm.create_with_context(
                context=context,
                parent_sid=sources[0],
                parents=sources,
                role=Role.USER,
            )
            with variable_service.install_inheritance(inheritance, new_sid):
                self._session_store.copy_active_profile_name(sources[0], new_sid)
                summary_history = History()
                summary_message = CharacterConversationMessage(
                    role=Role.USER,
                    character_name=SYSTEM_CHARACTER_NAME,
                    content=context,
                    visible_characters=[self.current_character_agent],
                )
                summary_history.add_message(
                    self.extend_summary_message_context(summary_message, new_sid)
                )
                self._session_store.write_history(new_sid, summary_history)
                for sid in [*sources, new_sid]:
                    if not sm.exists(sid) or sm.is_session_deleting(sid):
                        raise SessionVariableConflictError("Session changed during initialization",
                                                           logical_path=variable_service.source_path(sid))
        except BaseException as failure:
            if new_sid is not None:
                try:
                    sm.remove(new_sid)
                except BaseException as cleanup:
                    cleanup_failure = SessionVariableCleanupFailure("Failed to remove incomplete merged session")
                    cleanup_failure.__cause__ = cleanup
                    raise BaseExceptionGroup("Merge initialization and cleanup failed",
                                             [failure, cleanup_failure]) from None
            if isinstance(failure, SessionVariableError):
                return SessionMergeResult(
                    merged=False, sources=sources,
                    error=f"Variable inheritance rejected ({failure.code}) at {failure.logical_path}: {failure}. Repair the affected files and retry.",
                )
            raise

        for source_id in sources:
            sm.archive(source_id)

        logger.info(
            "Sessions merged | new=%s sources=%s summaries=%d",
            new_sid,
            sources,
            len(summaries),
        )
        return SessionMergeResult(
            merged=True,
            session_id=new_sid,
            sources=sources,
        )

    # -- Hook 支持（所有 loop 共享）----------------------------------------

    def _load_message_hooks(self) -> list[MessageHookDefinition]:
        """加载 custom_hooks 目录中的消息扩展 hook，结果按 loop 实例缓存。"""
        if self._message_hooks_cache is not None:
            return self._message_hooks_cache
        from entity.constant import Namespace
        hooks_dir: Path = self.app.get_system(ISandbox).get_base(Namespace.CUSTOM_HOOKS)
        hooks = load_message_hooks(hooks_dir, logger)
        self._message_hooks_cache = hooks
        return hooks

    def _get_workspace(self) -> str:
        """返回当前 loop 使用的 workspace 路径。"""
        return str(self.app.get_system(IRuntimeSystem).context.workspace)

    def _collect_hook_system_prompts(self) -> list[str]:
        """Collect hook instructions for this Loop without collecting message suffixes."""
        return collect_hook_system_prompts(
            hooks=self._load_message_hooks(),
            session_id=self.session_id,
            workspace=self._get_workspace(),
            runtime_ctx=self.app.get_system(IRuntimeSystem).context,
        )

    def _collect_hooks_context(
        self,
        session_id: str | None = None,
    ) -> tuple[str, str]:
        """收集 custom_hooks 的实时上下文。

        返回 (hooks_context, fixator_context)。hooks_context 只应作非持久化注入；
        fixator_context 应持久化为用户消息的 message_suffix。
        通过 collect_all_hooks_context 只遍历一次 hooks，避免重复调用 tag_fn。
        """
        sid = session_id or self.session_id
        hooks = self._load_message_hooks()
        workspace = self._get_workspace()
        return collect_all_hooks_context(
            hooks=hooks,
            session_id=sid,
            workspace=workspace,
            runtime_ctx=self.app.get_system(IRuntimeSystem).context,
        )

    def extend_summary_message_context(
        self,
        message: CharacterConversationMessage,
        session_id: str,
    ) -> CharacterConversationMessage:
        """为新摘要收集一次扩展，保留原消息身份且不修改原对象。"""
        hooks_context, fixator_context = self._collect_hooks_context(session_id=session_id)
        return message.model_copy(update={
            "message_suffix": fixator_context or None,
            "dynamic_message_suffix": hooks_context or None,
        })

    def build_compression_summary_message(
        self,
        summary: str,
        *,
        session_id: str,
    ) -> CharacterConversationMessage:
        """构造压缩摘要时收集一次钩子，不修改或保存 History。

        动态后缀仍仅在摘要是最后用户消息时发送，不强制重置钩子自身状态。
        """
        message = CharacterConversationMessage(
            role=Role.USER,
            character_name=SYSTEM_CHARACTER_NAME,
            content=summary,
            visible_characters=[self.current_character_agent],
        )
        return self.extend_summary_message_context(message, session_id)

    def _set_dynamic_suffix(
        self,
        history: History,
        hooks_context: str,
        ) -> None:
        """把非持久化的 hooks_context 设置到 History 最后一条 user 消息。

        由 CharacterConversationMessage.as_content 在 is_last_user_message=True 时自动附加。
        """
        if history.last_user_message is None:
            return
        history.last_user_message.dynamic_message_suffix = hooks_context or None


# ---------------------------------------------------------------------------
# IMainSessionLoop — 主会话 loop 接口
# ---------------------------------------------------------------------------

class IMainSessionLoop(ABC):
    """Shared main-session capabilities without inheriting the Agent Loop."""

    def _init_main_agent_identity(
        self, profile: LLMProfile | None, *, identity: MainAgentIdentity | None = None,
    ) -> None:
        from system.soul import read_main_agent_identity

        owner_id = self.loop.get_session_export_guard()[0]
        self._main_agent_identity = (
            identity.model_copy(update={"owner_id": owner_id, "revision": 1})
            if identity is not None else read_main_agent_identity(
                self.loop.app.get_system(IRuntimeSystem).context.agentspace,
                profile, owner_id=owner_id, revision=1,
            )
        )
        self._identity_reload_requested = False
        self._identity_notified: tuple[str, int] | None = None

    @property
    def main_agent_identity(self) -> MainAgentIdentity:
        return self._main_agent_identity

    @property
    def identity_refresh_pending(self) -> bool:
        return self._identity_reload_requested

    def prepare_main_agent_request(self) -> MainAgentRequestSnapshot:
        from system.soul import read_main_agent_identity, resolve_soul_files

        profile = self.capture_active_llm_profile()
        agentspace = self.loop.app.get_system(IRuntimeSystem).context.agentspace
        selection = resolve_soul_files(agentspace, profile)
        previous = self.main_agent_identity
        if self._identity_reload_requested or previous.soul_file != selection.soul_file:
            candidate = read_main_agent_identity(
                agentspace, profile, owner_id=previous.owner_id, revision=previous.revision + 1,
            )
            self._on_main_agent_identity_changing(previous, candidate)
            self._main_agent_identity = candidate
            self._identity_reload_requested = False
        return MainAgentRequestSnapshot(llm_profile=profile, identity=self.main_agent_identity)

    def request_identity_refresh(self) -> None:
        self._identity_reload_requested = True

    def _on_main_agent_identity_changing(
        self, previous: MainAgentIdentity, candidate: MainAgentIdentity,
    ) -> None:
        pass

    def _get_main_identity_agents(self) -> list[str] | None:
        return None

    def is_primary_agent(self, character_name: str) -> bool:
        return character_name == self.primary_agent_name

    async def publish_main_agent_identity(self) -> None:
        identity = self.main_agent_identity
        token = (self.loop.session_id, identity.revision)
        if token == self._identity_notified:
            return
        sink = self.loop.app.get_system(IFrontendSink)
        if sink.get_ws(self.loop.session_id) is None:
            return
        await sink.emit_main_agent_identity(
            self.loop.session_id, identity, agents=self._get_main_identity_agents(),
        )
        self._identity_notified = token

    @property
    @abstractmethod
    def loop_type(self) -> Loop:
        """Return the actual runtime type independently of indexed metadata."""
        ...

    # -- 主会话活动任务管理（强制中断基础）---------------------------------

    def _init_round_registry(self) -> None:
        """初始化主会话活动任务注册表。由主会话实现类在 ``super().__init__`` 后调用。"""
        self._interrupt_lock: asyncio.Lock = asyncio.Lock()
        self._active_round_task: asyncio.Task | None = None
        self._reply_tasks: set[asyncio.Task[Any]] = set()

    @asynccontextmanager
    async def reply_scope(self) -> AsyncIterator[None]:
        runtime = self.loop.app.get_system(IRuntimeSystem)
        task = asyncio.current_task()
        if task is None:
            raise LifecycleFailure("Reply operation requires an asyncio task")
        with runtime.admission():
            queue = self.loop.message_queue
            if queue is not None:
                queue.require_reply_admission()
            self._reply_tasks.add(task)
        entered = False
        try:
            queue = self.loop.message_queue
            if queue is not None:
                await queue.wait_handoff()
            async with self.loop._process_lock:
                runtime.require_running()
                if queue is not None:
                    queue.require_reply_admission()
                entered = True
                yield
        except BaseException as original:
            queue = self.loop.message_queue
            if queue is not None:
                queue.fail_outgoing_continuation()
            if isinstance(original, Exception):
                try:
                    self.loop.fail_active_goal(f"Session reply failed: {original}")
                except BaseException as closure:
                    raise BaseExceptionGroup("Session reply and goal closure failed", [original, closure]) from None
            raise
        finally:
            queue = self.loop.message_queue
            if entered and queue is not None:
                queue.abort_tool_reservations()
            self._reply_tasks.discard(task)
            if queue is not None:
                queue.request_idle_check()

    async def wait_reply_tasks(self) -> None:
        tasks = tuple(self._reply_tasks)
        if asyncio.current_task() in tasks:
            raise LifecycleFailure("Reply task cannot wait for itself")
        if tasks:
            await asyncio.wait(tasks)
            for task in tasks:
                if not task.cancelled():
                    error = task.exception()
                    if error is not None and not isinstance(error, ApplicationStoppingError):
                        raise error

    async def stop_reply_tasks(self) -> None:
        tasks = tuple(self._reply_tasks)
        if asyncio.current_task() in tasks:
            raise LifecycleFailure("Reply task cannot synchronously wait for itself")
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
            failures = []
            for task in done:
                if not task.cancelled():
                    error = task.exception()
                    if error is not None and not isinstance(error, ApplicationStoppingError):
                        failures.append(error)
            if pending:
                failures.append(LifecycleFailure("Main session reply tasks did not finish"))
            if failures:
                raise BaseExceptionGroup("Main reply shutdown failed", failures)

    def register_round_task(self, task: asyncio.Task | None) -> None:
        """登记已经取得处理锁的当前主会话回复任务。"""
        if task is None:
            return
        old = self._active_round_task
        if old is task:
            return
        if old is not None and not old.done():
            message = (
                f"Overlapping active round tasks for session={self.loop.session_id}: "
                f"old={old.get_name()} new={task.get_name()}"
            )
            logger.error(message)
            raise RuntimeError(message)
        self._active_round_task = task

    def unregister_round_task(self, task: asyncio.Task | None) -> None:
        """注销主会话回复任务；仅匹配当前登记任务时清除。"""
        if task is not None and self._active_round_task is task:
            self._active_round_task = None

    @property
    @abstractmethod
    def primary_agent_name(self) -> str:
        """Return the actual main Agent, not a representative participant."""
        ...

    def has_pending_replies(self) -> bool:
        return bool(self._reply_tasks)

    def active_round_task(self) -> asyncio.Task | None:
        return self._active_round_task

    def has_active_round(self) -> bool:
        """以「是否存在登记的活动任务」判定主会话是否忙碌，而非 _processing。"""
        task = self._active_round_task
        return task is not None and not task.done()

    async def interrupt_for_termination(self) -> None:
        """Stop the captured reply before waiting for termination resources."""
        task = self.active_round_task()
        if task is asyncio.current_task():
            return
        result = await self.request_interrupt(
            reason="goal_cancel", expected_round_task=task, match_expected_round=True,
        )
        if result.status not in ("idle", "cancelled") or self.has_active_round():
            raise LifecycleFailure("Cannot terminate a session while its reply is still active")

    async def request_interrupt(
        self,
        *,
        reason: str = "user",
        timeout: float = MAIN_SESSION_INTERRUPT_TIMEOUT,
        expected_round_task: asyncio.Task | None = None,
        match_expected_round: bool = False,
        ) -> MainSessionInterruptResult:
        """强制中断当前主会话轮次并等待收尾确认（权威结果）。

        流程：互斥 → 无活动任务直接 idle → 设置轮次取消信号 →
        终止活动子进程 → 协作式等待 → 超时后强制取消轮次 task。
        """
        sid = self.loop.session_id
        if reason == "user":
            from entity.constant.session_goals import GOAL_USER_CANCEL_REASON
            goals = self.loop.app.get_system(ISessionManager).goals
            goals.invalidate(sid)
            goals.end_active(sid, status=GoalStatus.cancelled, reason=GOAL_USER_CANCEL_REASON)
        started = asyncio.get_running_loop().time()
        async with self._interrupt_lock:
            task = self._active_round_task
            if match_expected_round and task is not expected_round_task:
                return MainSessionInterruptResult(accepted=True, status="idle", session_id=sid, reason=reason)
            queue = self.loop.message_queue
            cancelled_continuation = queue is not None and queue.cancel_loop_continuations()
            if task is None or task.done():
                return MainSessionInterruptResult(
                    accepted=True, status="cancelled" if cancelled_continuation else "idle",
                    session_id=sid, reason=reason,
                )

            self.loop._cancel_event.set()

            # 终止本会话登记的活动子进程树。
            try:
                self.loop.app.get_system(ISandbox).kill_active(sid)
            except Exception:
                logger.warning(
                    "kill_active failed during interrupt | session=%s", sid, exc_info=True,
                )

            # 先给协作式退出完整窗口；超时后才强制取消轮次 task。
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "Interrupt cooperative cleanup timed out; forcing round cancellation | "
                    "session=%s task=%s",
                    sid,
                    task.get_name(),
                )
                task.cancel()
            except asyncio.CancelledError:
                if task.cancelled():
                    logger.info(
                        "Interrupt completed by target task cancellation | session=%s elapsed_ms=%d",
                        sid,
                        int((asyncio.get_running_loop().time() - started) * 1000),
                    )
                    return MainSessionInterruptResult(
                        accepted=True, status="cancelled", session_id=sid, reason=reason,
                    )
                raise
            except Exception as exc:
                logger.exception("Interrupt cooperative cleanup failed | session=%s", sid)
                return MainSessionInterruptResult(
                    accepted=True, status="failed", session_id=sid, reason=reason,
                    error=f"{type(exc).__name__}: {exc}",
                )
            else:
                logger.info(
                    "Interrupt completed cooperatively | session=%s elapsed_ms=%d",
                    sid,
                    int((asyncio.get_running_loop().time() - started) * 1000),
                )
                return MainSessionInterruptResult(
                    accepted=True, status="cancelled", session_id=sid, reason=reason,
                )

            try:
                await asyncio.wait_for(
                    asyncio.shield(task),
                    timeout=MAIN_SESSION_INTERRUPT_FORCE_CANCEL_TIMEOUT,
                )
            except asyncio.TimeoutError:
                total_timeout = timeout + MAIN_SESSION_INTERRUPT_FORCE_CANCEL_TIMEOUT
                logger.error(
                    "Interrupt forced cleanup timed out | session=%s task=%s timeout=%.3f",
                    sid,
                    task.get_name(),
                    total_timeout,
                )
                return MainSessionInterruptResult(
                    accepted=True, status="timeout", session_id=sid, reason=reason,
                    error=f"round cleanup exceeded {total_timeout}s",
                )
            except asyncio.CancelledError:
                if not task.cancelled():
                    raise
            except Exception as exc:
                logger.exception("Interrupt forced cleanup failed | session=%s", sid)
                return MainSessionInterruptResult(
                    accepted=True, status="failed", session_id=sid, reason=reason,
                    error=f"{type(exc).__name__}: {exc}",
                )

            logger.info(
                "Interrupt completed after forced cancellation | session=%s elapsed_ms=%d",
                sid,
                int((asyncio.get_running_loop().time() - started) * 1000),
            )
            return MainSessionInterruptResult(
                accepted=True, status="cancelled", session_id=sid, reason=reason,
            )

    @property
    def loop(self) -> BaseAgentLoop:
        """返回当前 loop 的实例。"""
        if isinstance(self, BaseAgentLoop):
            return self
        raise ValueError("current instance is not a BaseAgentLoop")

    def record_activity_event(
        self,
        kind: ActivityEventKind,
        phase: ActivityEventPhase,
        status: ActivityEventStatus,
        *,
        activity_id: str | None,
        input_sequences: list[int] | None = None,
        stream_id: str | None = None,
        tool_call_id: str | None = None,
        character_name: str | None = None,
        tool_name: str | None = None,
        duration_ms: int | None = None,
        ) -> ActivityEvent:
        return self.loop.record_activity_event(
            kind,
            phase,
            status,
            activity_id=activity_id,
            input_sequences=input_sequences,
            stream_id=stream_id,
            tool_call_id=tool_call_id,
            character_name=character_name,
            tool_name=tool_name,
            duration_ms=duration_ms,
        )

    def ensure_main_session_activity(
        self,
        source: MainSessionActivitySource,
        *,
        character_name: str | None = None
        ) -> str:
        return self.loop.ensure_main_session_activity(
            source,
            character_name=character_name,
        )

    def set_main_session_activity_phase(
        self,
        activity_id: str,
        phase: MainSessionActivityPhase,
        *,
        stream_id: str | None = None,
        character_name: str | None = None
        ) -> None:
        self.loop.set_main_session_activity_phase(
            activity_id,
            phase,
            stream_id=stream_id,
            character_name=character_name,
        )

    def get_main_session_activity(self) -> MainSessionActivitySnapshot | None:
        return self.loop.get_main_session_activity()

    def finish_main_session_activity(self, activity_id: str) -> None:
        self.loop.finish_main_session_activity(activity_id)

    def is_active(self) -> bool:
        return self.loop.is_active()

    @property
    @abstractmethod
    def current_character_agent(self) -> str:
        """返回当前 loop 对应的 agent 角色名，用于 History 视图过滤。"""

    @abstractmethod
    def pop_session_rotated(self) -> str | None:
        """取出并移除 session 旋转通知（old_sid → new_sid）。"""

    @abstractmethod
    def get_token_usage(self) -> int:
        """返回当前会话累计 token 消耗。"""

    @abstractmethod
    def get_context_tokens(self, character_name: str | None = None) -> int:
        """返回当前上下文 token 数。"""

    def get_usage_snapshot(self) -> TokenUsageRecord:
        return self.loop.get_usage_snapshot()

    def get_context_limits(self) -> dict[str, AgentContextLimit]:
        """Project the main Agent's currently configured model and context limit."""
        profile = self.capture_active_llm_profile()
        return {
            self.primary_agent_name: AgentContextLimit(
                max_context_tokens=profile.max_context_tokens if profile is not None else None,
                model=profile.model if profile is not None else None,
            ),
        }

    @abstractmethod
    def set_profile(self, profile: LLMProfile | None) -> None:
        """切换主会话的活动 Profile；None 表示明确无配置。"""

    @abstractmethod
    def capture_active_llm_profile(self) -> LLMProfile | None:
        """Capture the latest committed main-session Profile."""

    @abstractmethod
    def get_tool_availability_scope(self) -> ToolAvailability:
        """返回当前 loop 的工具可用性 scope。

        dispatch 层用 (entry.availability & scope) == 0 拦截不在当前 scope 内的工具。
        """

    def get_tool_input_injector(self, *, character_name: str) -> "ToolInputInjector | None":
        """Return per-call input reservation material independently of the tool body."""
        return None

    @abstractmethod
    def can_respond_as(self, character_name: str) -> bool:
        """Return whether this main-session Loop can respond as the named Agent."""
        ...

    async def report_unavailable_dynamic_target(self, character_name: str) -> None:
        """Persist and display an accepted input's unavailable response target."""
        text = DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE_STATUS.format(character_name=character_name)
        self.loop.append_system_status(text, session_id=self.loop.session_id)
        await self.loop.get_sink().emit_system_message(self.loop.session_id, text)

    def set_on_round_done(self, cb: Callable[[Any], Awaitable[None]] | None) -> None:
        """注册轮次后回调（SP-5 D2）。默认空实现；BaseAgentLoop 提供真实存储。

        MessageRouter.handle_user_message 在 WS 消息入队前调用，run_pending_round
        锁外末尾调用该回调以完成 WS 重映射/token 推送/进化触发。
        """
        pass

    def get_on_round_done(self) -> Callable[[Any], Awaitable[None]] | None:
        return self.loop.get_on_round_done()

    async def notify_round_done(self) -> None:
        callback = self.get_on_round_done()
        if callback is not None:
            await callback(self)

    def is_current_session_loop(self) -> bool:
        return self.loop.app.get_system(ISessionManager).get_loop(self.loop.session_id) is self

    @abstractmethod
    async def run_loop_continuation(self, state: LoopContinuationState) -> None:
        """Continue committed History once, under the replacement queue's ownership."""
        ...

    @abstractmethod
    async def run_pending_round(self, *, reservation_id: str) -> bool:
        """Reserve inputs after taking the reply lock; return whether any were taken.

        An empty batch must not create activity or start a model request. A taken
        batch returns True even when its response is skipped after saving inputs.
        """

    @abstractmethod
    async def resume(self) -> str:
        """从当前历史状态恢复工具链执行。

        清除中断/厌恶标志，重置工具调用计数器，
        从当前历史构建 messages 并重新进入工具循环。
        不追加任何 user 消息。
        返回助手回复文本（空串表示无回复）。
        """


# ---------------------------------------------------------------------------
# BasePrivateChatAgentLoop — 1-on-1 私聊 Agent 循环基类
# ---------------------------------------------------------------------------

class BasePrivateChatAgentLoop(BaseAgentLoop):
    """1-on-1 私聊 Agent 循环的抽象基类。

    继承 ``BaseAgentLoop``，补充标准 OpenAI 格式历史、LLM 调用、工具执行、
    memory 和 custom_hooks 能力。

    子类必须实现以下工厂方法：
    - _get_context() → Any
    - _get_tool_definitions() → list[dict]
    - _on_context_over_limit() → None
    - _build_system_prompt() → list[str]
    """

    def __init__(
        self,
        app: Application,
        session_id: str
        ) -> None:
        super().__init__(app, session_id)

    # -- 抽象方法 ---------------------------------------------------------

    @abstractmethod
    def _get_context(self) -> Any:
        """返回当前 loop 的 RuntimeContext 或 SubRuntimeContext。"""
        ...

    @abstractmethod
    def _get_tool_definitions(self) -> list[dict]:
        """返回当前 loop 可用的工具 schema 列表。"""
        ...

    @abstractmethod
    async def _on_context_over_limit(self) -> None:
        """上下文超限时的处理策略。"""
        ...

    @abstractmethod
    def _build_system_prompt(self, *, profile: LLMProfile | None) -> list[str]:
        """构建系统提示词段落列表。"""
        ...

    # -- 历史管理 ---------------------------------------------------------

    def _get_history(self) -> History:
        return self._history

    def _append_history(self, message: BaseMessage) -> None:
        self._history.add_message(message)

    def _build_history_messages(
        self, *, profile: LLMProfile | None
    ) -> list[BaseMessage]:
        """构建发送给 LLM 的完整历史消息列表（含 system prompt）。

        hooks_context 已在追加用户消息时通过
        History.last_user_message.dynamic_message_suffix 注入，本函数不再处理。
        """
        system_prompts = self._build_system_prompt(profile=profile)
        return build_full_history_messages(
            system_prompts=system_prompts,
            history=self._history,
            current_character_agent=self.current_character_agent,
        )
