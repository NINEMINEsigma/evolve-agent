"""Pre-message pure types, with no method definitions.

This package must not depend on entity.messages or entity.puretype_after,
including through TYPE_CHECKING imports. Types that require defined message
models belong in the sibling entity.puretype_after package, which exports them
independently. The message definition layer must not import that later package.

The original puretype.py module is split by responsibility:
    _base       : MessageContent, TypedMessageContent, ContentBlock, content block models, Role, ToolDangerLevel
    tool        : ToolBatchDecision, ToolsetCatalogEntry
    approval    : ApprovalMode, SessionApprovalModeState, ApprovalPolicy, ApprovalOutcome,
                  ApprovalResult, ApprovalProfileUpdateRequest, ApprovalProfileState,
                  ApprovalProfileMutationResponse, ToolCallMeta, ToolAllowlistEntry
    metadata    : MetadataProfileUpdateRequest, MetadataProfileState, MetadataProfileMutationResponse
    modality    : ModalityType, ModalityProfileState, ModalityProfileUpdateRequest,
                  ModalityProfileMutationResponse, ModalityProfileStates
    llm         : ToolCallRequest, Usage, MessageMetrics, ToolCallDeltaPhase,
                  ToolCallDelta, LLMProfile, LLMProfileData, LLMProfilePayload,
                  LLMProfileUpdateRequest, LLMProfileDeleteRequest, LLMProfileMutationResponse,
                  LLMProfileDeleteResult, ModalityCapability
    skills      : SkillPayload, SkillInfo
    hooks       : MessageHookDefinition
    session     : SessionStatus, SessionInfo, SessionView, SessionListResponse, SessionRuntimeStatus,
                  SessionTabCapabilities, SessionTerminationResult,
                  SessionTagsUpdateRequest, SessionTitleUpdateRequest, SessionMessageEditRequest,
                  SessionRegenerateRequest, SessionMergeRequest,
                  SessionMessageEditResult, SessionMessageDeletionResult,
                  SessionRegenerateResult, SessionToolResources,
                  SessionRuntimeResourceTransferResult, SessionMergeResult,
                  History skeleton/page/resource DTO, SessionMessageEntry, QueuedMessage
    token_usage : AgentContextUsage, TokenUsageRecord, LegacyTokenUsageRecord
    session_query : SessionQueryRequest, SessionQueryItem, SessionQueryPage
    interagent  : Main-session MCP requests, usage, endpoint and conversation results
    subagent    : SubAgentStatus, SubAgentFeedback, SubAgentPendingApproval,
                  SubAgentLaunchResult, SubAgentChatResult, SubAgentApprovalResult,
                  SubAgentStopResult, SubAgentSnapshot, SubAgentSnapshotResponse,
                  SubAgentUpdate
    agent       : AgentProfile, SubRuntimeContext
    ws          : MessageType, Message, ConfirmResponseRequest, AskResponseRequest,
                  StreamDeltaEvent, StreamDoneEvent, StreamEvent,
                  HistoryRowLink, ClientDiagnosticKind, ClientDiagnosticPhase, ClientDiagnostic
    lsp         : LSPState, LSPDiagnostic, LSPReference, LSPDefinition, LSPSymbol
    runtime     : SystemInfo, ClientInfo, ProcessLineStreamResult
    shell       : ShellInfo, ShellStopResult, ShellOutputSlice
    resource_cleanup : CleanupWarning, CleanupReport
    browser     : HeadlessCleanupResult
    sandbox     : DynamicSandboxSpace, DynamicSandboxSpaceData
    extools     : CronTaskInfo, DynamicEndpointInfo, DynamicEndpointAddress,
                  DynamicEndpointStoreV2, DynamicEndpointRequest, DynamicEndpointInput
    agentspace  : AgentspaceEntry/Event/FileSnapshot/Lock/Trash 与 REST 请求模型

Retained public pre-message types are explicitly re-exported here, preserving
``from entity.puretype import X`` for those types only. Post-message types are
not re-exported here; import them from entity.puretype_after.
"""

from .json_value import JSONObject, JSONValue
from .context_limit import (
    ContextLimitMode, ContextLimitAction, SessionContextLimitData,
    SessionContextLimitState, SessionContextLimitUpdateRequest,
)
from .hooks import MessageHookDefinition
from .loop_continuation import LoopContinuationState
from .soul import (
    SoulFilesResponse, SoulFileSelection, MainAgentIdentity, MainAgentRequestSnapshot,
    AgentRequestSnapshot,
)
from .tool_state import (
    GoalMutationToolState, HistoryCompressionState, RefreshIdentityState,
)
from .multi_agent import AgentResponse
from .mods import ModMetadata, ModCatalog, ModDocument, ModRenderContext, ModReadRequest
from .http import HTTPErrorDetail
from .agent_settings import (
    AgentLoopSettingsData,
    AgentLoopSettingsUpdateRequest,
    AgentLoopSettingsState,
)
from .session_file_changes import (
    SessionFileChangeActor, SessionFileChangeOperation, SessionFileChangeEntry,
    SessionFileChangesData, SessionFileChangesSummary, SessionFileChangesPage,
)
from .session_media import (
    MediaPolicy,
    SessionMediaItem,
    SessionMediaListResponse,
    SessionMediaPolicyTotals,
    SessionMediaUpdateRequest,
    SessionMediaUpdateResponse,
)
from .session_variables import (
    SessionVariableFileIdentity, SessionVariableDirectoryIdentity,
    SessionVariableMetadata, SessionVariableIssue, SessionVariableEntry,
    SessionVariablePoolResponse, SessionVariableSnapshotNode,
    SessionVariableSourceSnapshot, SessionVariableInheritanceData,
)
from ._base import (
    MessageContent,
    TypedMessageContent,
    ContentBlock,
    TextContentBlock,
    ImageURLContent,
    ImageContentBlock,
    AudioInputContent,
    AudioContentBlock,
    VideoURLContent,
    VideoContentBlock,
    Role,
    ToolDangerLevel,
    TOOL_DANGER_LEVEL_ORDER,
)
from .tool import ToolBatchDecision, ToolsetCatalogEntry
from .approval import (
    ApprovalMode,
    SessionApprovalModeState,
    ApprovalPolicy,
    ApprovalOutcome,
    ApprovalResult,
    ApprovalProfileUpdateRequest,
    ApprovalProfileState,
    ApprovalProfileMutationResponse,
    ToolCallMeta,
    ToolAllowlistEntry,
)
from .mcp import MCPBridgeCall, MCPConfigLocation, MCPOAuthProviderEntry
from .lifecycle import (
    ManagedTaskRecord,
    SyncToolCallRecord,
    InputDelivery,
    ShutdownInputReport,
)
from .metadata import (
    MetadataProfileUpdateRequest,
    MetadataProfileState,
    MetadataProfileMutationResponse,
    ToolchainSummaryProfileUpdateRequest,
    ToolchainSummaryProfileState,
    ToolchainSummaryProfileMutationResponse,
)
from .modality import (
    ModalityDescriptionResult,
    ModalityType,
    ModalityProfileState,
    ModalityProfileUpdateRequest,
    ModalityProfileMutationResponse,
    ModalityProfileStates,
)
from .llm import (
    RequestPayloadMeasurement,
    ToolCallRequest,
    Usage,
    MessageMetrics,
    ReplyDisplayPart,
    ReplyTextPart,
    ToolCallDeltaPhase,
    ToolCallDelta,
    LLMProfile,
    LLMProfileData,
    LLMProfilePayload,
    LLMProfileUpdateRequest,
    LLMProfileDeleteRequest,
    LLMProfileMutationResponse,
    LLMProfileDeleteResult,
    SessionLlmProfileState,
    ModalityCapability,
)
from .skills import (
    SkillPayload,
    SkillInfo,
)
from .session_visual import (
    SessionVisualKind,
    SessionVisualProbeMode,
    SessionVisualStatus,
    SessionVisualSource,
    SessionVisualResourceState,
    SessionVisualResources,
)
from .subagent import (
    SubAgentStatus,
    SubAgentReplyWait,
    SubAgentFeedback,
    SubAgentFeedbackDelivery,
    SubAgentPendingApproval,
    SubAgentApprovalDecisionResult,
    SubAgentLaunchResult,
    SubAgentChatResult,
    SubAgentApprovalResult,
    SubAgentStopResult,
    SubAgentSnapshot,
    SubAgentSnapshotResponse,
    SubAgentUpdate,
)
from .session import (
    SessionStatus,
    MainSessionActivitySource,
    MainSessionActivityPhase,
    MainSessionActivitySnapshot,
    SessionRuntimeStatus,
    SessionTabCapabilities,
    SessionInfo,
    SessionView,
    SessionListResponse,
    SessionTerminationResult,
    SessionTagsUpdateRequest,
    SessionTitleUpdateRequest,
    SessionMessageEditRequest,
    SessionRegenerateRequest,
    SessionMergeRequest,
    SessionMessageEditResult,
    SessionMessageDeletionResult,
    SessionRegenerateResult,
    SessionToolResources,
    SessionRuntimeResourceTransferResult,
    SessionMergeResult,
    InitialSessionProfile,
    CreatedMainSession,
    SessionHistoryRowKind,
    SessionHistoryToolCardStatus,
    SessionHistoryToolCard,
    SessionHistorySkeletonRow,
    SessionHistorySkeletonResponse,
    SessionHistoryContentRow,
    SessionHistoryPageResponse,
    SessionHistoryImageResource,
    SessionHistoryDownloadResource,
    SessionHistoryResourcesResponse,
    SessionMessageEntry,
    GoalExecutionTicket,
    QueuedMessage,
    MainSessionInterruptResult,
    ToolChainSpan,
)
from .session_query import SessionQueryRequest, SessionQueryItem, SessionQueryPage
from .token_usage import AgentContextUsage, TokenUsageRecord, LegacyTokenUsageRecord
from .interagent import (
    SessionReferenceRequest, SessionEndpointsRequest, SessionConversationRequest,
    CreateSessionRequest, CreateSessionResult, ListLLMProfilesRequest, ListLLMProfilesResult,
    SendSessionMessageRequest, SendSessionMessageResult, LocalCreateSessionResult,
    AgentContextLimit, CurrentAgentContext, SessionUsageResult,
    InteragentEndpoint, SessionEndpointsResult, EnsureEndpointResult,
    SessionConversationItem, SessionConversationPage,
)
from .session_goals import (
    TodoStatus, GoalStatus, GoalJournalKind, GoalTransferState,
    SessionTodoItem, GoalTodoSnapshot, SessionGoalRecord, GoalJournalEntry,
    SessionGoalsData, GoalTransferDeletionAuthorization, GoalTransferRecord,
    TodoCreateInput, TodoUpdateInput, TodoMutationRequest,
    GoalStartRequest, GoalUpdateRequest, GoalLogRequest, GoalCloseRequest, ReadTodosRequest, ReadGoalRequest,
    GoalMutationReceipt, TodoStatusCounts, GoalSummary, SessionGoalsSummary,
    SessionTodoView, SessionTodosPage, SessionGoalsPage, GoalDetailInfo,
    GoalDetailResponse, GoalTodosPage, GoalJournalPage,
    GoalCancelRequest, GoalCancelResponse, GoalMutationGuard,
    GoalPromptSnapshot, GoalContinuationTransfer, GoalContinuationHandoff, GoalRecoveryIndex,
)
from .session_export import (
    SessionExportStamp, SessionExportHistorySnapshot, SessionExportVisualEntry,
    SessionExportLimits, SessionExportSnapshotResponse, SessionExportResourceSource,
    SessionExportResourceRequest, SessionExportResourceProof,
    SessionExportVerifyRequest, SessionExportVerifyResponse, SessionExportResourceIssue,
)
from .agent import (
    AgentProfile,
    SubRuntimeContext,
    CharacterProfile,
    CharacterAvatarEntry,
    CharacterAvatarsResponse,
    CharacterProfileEntry,
    CharacterProfilesResponse,
)
from .ws import (
    MessageType,
    UserMessageTargetDelivery,
    UserMessageDeliveryEvent,
    Message,
    StreamDeltaEvent,
    StreamDoneEvent,
    StreamEvent,
    HistoryUpdatedEvent,
    HistoryRowLink,
    ClientDiagnosticKind,
    ClientDiagnosticPhase,
    ClientDiagnostic,
    ConfirmResponseRequest,
    AskAnswerItem,
    AskResponseRequest,
)
from .output_events import (
    AgentOutputKind,
    AgentOutputEvent,
    ToolCallOutput,
    ToolResultOutput,
    ToolCallsDiscardedOutput,
    HistoryUpdatedOutput,
    UserMessageOutput,
    AssistantMessageOutput,
    StreamDeltaOutput,
    StreamDoneOutput,
    UsageUpdateOutput,
    ProgressOutput,
    SubagentUpdateOutput,
    SystemMessageOutput,
    MainAgentIdentityOutput,
    ApprovalModeOutput,
    ApprovalPendingOutput,
    ApprovalDecisionOutput,
    SubAgentStateOutput,
)
from .lsp import (
    LSPState,
    LSPDiagnostic,
    LSPReference,
    LSPDefinition,
    LSPSymbol,
)
from .runtime import (
    SystemInfo,
    ClientInfo,
    ProcessLineStreamResult,
)
from .resource_cleanup import CleanupReport, CleanupWarning
from .browser import HeadlessCleanupResult
from .run_script import (
    BoundedProcessResult,
    ScriptEdit, ScriptRequest, PreparedScript, ScriptOwner, ShellReservation, ScriptResult,
)
from .shell import (
    ShellCommandSnapshot,
    ShellInfo,
    ShellOutputSlice,
    ShellStopResult,
)
from .sandbox import (
    DynamicSandboxSpace,
    DynamicSandboxSpaceData,
)
from .sandbox_spaces import (
    DynamicSandboxSpaceCreateRequest,
    DynamicSandboxSpaceUpdateRequest,
)
from .extools import (
    CronTaskInfo,
    DynamicEndpointInfo,
    DynamicEndpointAddress,
    DynamicEndpointStoreV2,
    DynamicEndpointRequest,
    DynamicEndpointInput,
)
from .agentspace import (
    AgentspaceEntryKind,
    AgentspaceEventKind,
    AgentspaceEventSource,
    AgentspaceTrashState,
    AgentspaceEntry,
    AgentspacePathIdentity,
    AgentspaceFileSnapshot,
    AgentspaceLockOwner,
    AgentspaceLockInfo,
    AgentspaceEvent,
    AgentspaceTrashEntry,
    AgentspaceOperationRequest,
    AgentspaceWriteRequest,
    AgentspaceWriteResponse,
    AgentspacePathRequest,
    AgentspaceRenameRequest,
)

__all__ = [
    "ContextLimitMode", "ContextLimitAction", "SessionContextLimitData",
    "SessionContextLimitState", "SessionContextLimitUpdateRequest",
    "SessionReferenceRequest", "SessionEndpointsRequest", "SessionConversationRequest",
    "CreateSessionRequest", "CreateSessionResult", "ListLLMProfilesRequest", "ListLLMProfilesResult",
    "SendSessionMessageRequest", "SendSessionMessageResult", "LocalCreateSessionResult",
    "AgentContextLimit", "CurrentAgentContext", "SessionUsageResult",
    "InteragentEndpoint", "SessionEndpointsResult", "EnsureEndpointResult",
    "SessionConversationItem", "SessionConversationPage",
    "MessageHookDefinition",
    "LoopContinuationState",
    "SoulFilesResponse", "SoulFileSelection", "MainAgentIdentity", "MainAgentRequestSnapshot",
    "AgentRequestSnapshot",
    "JSONObject", "JSONValue",
    "GoalMutationToolState",
    "HistoryCompressionState", "RefreshIdentityState",
    "AgentResponse",
    "GoalExecutionTicket", "TodoStatus", "GoalStatus", "GoalJournalKind", "GoalTransferState",
    "SessionTodoItem", "GoalTodoSnapshot", "SessionGoalRecord", "GoalJournalEntry",
    "SessionGoalsData", "GoalTransferDeletionAuthorization", "GoalTransferRecord",
    "TodoCreateInput", "TodoUpdateInput", "TodoMutationRequest",
    "GoalStartRequest", "GoalUpdateRequest", "GoalLogRequest", "GoalCloseRequest", "ReadTodosRequest", "ReadGoalRequest",
    "GoalMutationReceipt", "TodoStatusCounts", "GoalSummary", "SessionGoalsSummary",
    "SessionTodoView", "SessionTodosPage", "SessionGoalsPage", "GoalDetailInfo",
    "GoalDetailResponse", "GoalTodosPage", "GoalJournalPage",
    "GoalCancelRequest", "GoalCancelResponse", "GoalMutationGuard",
    "GoalPromptSnapshot", "GoalContinuationTransfer", "GoalContinuationHandoff", "GoalRecoveryIndex",
    "ModMetadata", "ModCatalog", "ModDocument", "ModRenderContext", "ModReadRequest",
    "HTTPErrorDetail",
    "AgentLoopSettingsData",
    "AgentLoopSettingsUpdateRequest",
    "AgentLoopSettingsState",
    "SessionFileChangeActor", "SessionFileChangeOperation", "SessionFileChangeEntry",
    "SessionFileChangesData", "SessionFileChangesSummary", "SessionFileChangesPage",
    "SessionExportStamp", "SessionExportHistorySnapshot", "SessionExportVisualEntry",
    "SessionExportLimits", "SessionExportSnapshotResponse", "SessionExportResourceSource",
    "SessionExportResourceRequest", "SessionExportResourceProof",
    "SessionExportVerifyRequest", "SessionExportVerifyResponse", "SessionExportResourceIssue",
    "MediaPolicy",
    "SessionMediaItem",
    "SessionMediaListResponse",
    "SessionMediaPolicyTotals",
    "SessionMediaUpdateRequest",
    "SessionMediaUpdateResponse",
    "ModalityDescriptionResult",
    "SessionVariableFileIdentity", "SessionVariableDirectoryIdentity",
    "SessionVariableMetadata", "SessionVariableIssue", "SessionVariableEntry",
    "SessionVariablePoolResponse", "SessionVariableSnapshotNode",
    "SessionVariableSourceSnapshot", "SessionVariableInheritanceData",
    "MCPBridgeCall",
    "MCPConfigLocation",
    "MCPOAuthProviderEntry",
    "ManagedTaskRecord",
    "SyncToolCallRecord",
    "InputDelivery",
    "ShutdownInputReport",
    "SubAgentFeedbackDelivery",
    "SessionVisualKind",
    "SessionVisualProbeMode",
    "SessionVisualStatus",
    "SessionVisualSource",
    "SessionVisualResourceState",
    "SessionVisualResources",
    # _base
    "MessageContent",
    "TypedMessageContent",
    "ContentBlock",
    "TextContentBlock",
    "ImageURLContent",
    "ImageContentBlock",
    "AudioInputContent",
    "AudioContentBlock",
    "VideoURLContent",
    "VideoContentBlock",
    "Role",
    "ToolDangerLevel",
    "TOOL_DANGER_LEVEL_ORDER",
    "ToolBatchDecision",
    "ToolsetCatalogEntry",
    # approval
    "ApprovalMode",
    "SessionApprovalModeState",
    "ApprovalPolicy",
    "ApprovalOutcome",
    "ApprovalResult",
    "ApprovalProfileUpdateRequest",
    "ApprovalProfileState",
    "ApprovalProfileMutationResponse",
    "MetadataProfileUpdateRequest",
    "MetadataProfileState",
    "MetadataProfileMutationResponse",
    "ToolchainSummaryProfileUpdateRequest",
    "ToolchainSummaryProfileState",
    "ToolchainSummaryProfileMutationResponse",
    # modality
    "ModalityType",
    "ModalityProfileState",
    "ModalityProfileUpdateRequest",
    "ModalityProfileMutationResponse",
    "ModalityProfileStates",
    "ToolCallMeta",
    "ToolAllowlistEntry",
    # llm
    "RequestPayloadMeasurement",
    "ToolCallRequest",
    "Usage",
    "MessageMetrics",
    "ReplyDisplayPart",
    "ReplyTextPart",
    "ToolCallDeltaPhase",
    "ToolCallDelta",
    "LLMProfile",
    "LLMProfileData",
    "LLMProfilePayload",
    "LLMProfileUpdateRequest",
    "LLMProfileDeleteRequest",
    "LLMProfileMutationResponse",
    "LLMProfileDeleteResult",
    "SessionLlmProfileState",
    "ModalityCapability",
    # skills
    "SkillPayload",
    "SkillInfo",
    # subagent
    "SubAgentStatus",
    "SubAgentReplyWait",
    "SubAgentFeedback",
    "SubAgentPendingApproval",
    "SubAgentApprovalDecisionResult",
    "SubAgentLaunchResult",
    "SubAgentChatResult",
    "SubAgentApprovalResult",
    "SubAgentStopResult",
    "SubAgentSnapshot",
    "SubAgentSnapshotResponse",
    "SubAgentUpdate",
    # session
    "SessionStatus",
    "MainSessionActivitySource",
    "MainSessionActivityPhase",
    "MainSessionActivitySnapshot",
    "SessionRuntimeStatus",
    "SessionTabCapabilities",
    "SessionInfo",
    "SessionView",
    "SessionListResponse",
    "SessionQueryRequest",
    "SessionQueryItem",
    "SessionQueryPage",
    "SessionTerminationResult",
    "SessionTagsUpdateRequest",
    "SessionTitleUpdateRequest",
    "SessionMessageEditRequest",
    "SessionRegenerateRequest",
    "SessionMergeRequest",
    "SessionMessageEditResult",
    "SessionMessageDeletionResult",
    "SessionRegenerateResult",
    "SessionToolResources",
    "SessionRuntimeResourceTransferResult",
    "SessionMergeResult",
    "InitialSessionProfile",
    "CreatedMainSession",
    "SessionHistoryRowKind",
    "SessionHistoryToolCardStatus",
    "SessionHistoryToolCard",
    "SessionHistorySkeletonRow",
    "SessionHistorySkeletonResponse",
    "SessionHistoryContentRow",
    "SessionHistoryPageResponse",
    "SessionHistoryImageResource",
    "SessionHistoryDownloadResource",
    "SessionHistoryResourcesResponse",
    "SessionMessageEntry",
    "TokenUsageRecord",
    "AgentContextUsage", "LegacyTokenUsageRecord",
    "QueuedMessage",
    "MainSessionInterruptResult",
    "ToolChainSpan",
    # agent
    "AgentProfile",
    "SubRuntimeContext",
    "CharacterProfile",
    "CharacterAvatarEntry",
    "CharacterAvatarsResponse",
    "CharacterProfileEntry",
    "CharacterProfilesResponse",
    # ws
    "UserMessageTargetDelivery",
    "UserMessageDeliveryEvent",
    "MessageType",
    "Message",
    "StreamDeltaEvent",
    "StreamDoneEvent",
    "StreamEvent",
    "HistoryUpdatedEvent",
    "HistoryRowLink",
    "ConfirmResponseRequest",
    "AskAnswerItem",
    "AskResponseRequest",
    # output events
    "AgentOutputKind",
    "AgentOutputEvent",
    "ToolCallOutput",
    "ToolResultOutput",
    "ToolCallsDiscardedOutput",
    "HistoryUpdatedOutput",
    "UserMessageOutput",
    "AssistantMessageOutput",
    "StreamDeltaOutput",
    "StreamDoneOutput",
    "UsageUpdateOutput",
    "ProgressOutput",
    "SubagentUpdateOutput",
    "SystemMessageOutput",
    "MainAgentIdentityOutput",
    "ApprovalModeOutput",
    "ApprovalPendingOutput",
    "ApprovalDecisionOutput",
    "SubAgentStateOutput",
    # lsp
    "LSPState",
    "LSPDiagnostic",
    "LSPReference",
    "LSPDefinition",
    "LSPSymbol",
    # runtime
    "SystemInfo",
    "ClientInfo",
    "ProcessLineStreamResult",
    # shell
    "BoundedProcessResult",
    "ScriptEdit", "ScriptRequest", "PreparedScript", "ScriptOwner", "ShellReservation", "ScriptResult",
    "ShellCommandSnapshot",
    "ShellInfo",
    "ShellOutputSlice",
    "ShellStopResult",
    "CleanupWarning",
    "CleanupReport",
    "HeadlessCleanupResult",
    # sandbox
    "DynamicSandboxSpace",
    "DynamicSandboxSpaceData",
    "DynamicSandboxSpaceCreateRequest",
    "DynamicSandboxSpaceUpdateRequest",
    # extools
    "CronTaskInfo",
    "DynamicEndpointInfo",
    "DynamicEndpointAddress",
    "DynamicEndpointStoreV2",
    "DynamicEndpointRequest",
    "DynamicEndpointInput",
    # agentspace
    "AgentspaceEntryKind",
    "AgentspaceEventKind",
    "AgentspaceEventSource",
    "AgentspaceTrashState",
    "AgentspaceEntry",
    "AgentspacePathIdentity",
    "AgentspaceFileSnapshot",
    "AgentspaceLockOwner",
    "AgentspaceLockInfo",
    "AgentspaceEvent",
    "AgentspaceTrashEntry",
    "AgentspaceOperationRequest",
    "AgentspaceWriteRequest",
    "AgentspaceWriteResponse",
    "AgentspacePathRequest",
    "AgentspaceRenameRequest",
]
