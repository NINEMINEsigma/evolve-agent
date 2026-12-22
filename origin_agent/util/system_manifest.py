"""Build the application's System manifest without registering or awakening Systems."""

from __future__ import annotations

from typing import TYPE_CHECKING

from interface.agentspace_service import IAgentspaceService
from interface.approval_system import IApprovalSystem
from interface.browser_system import IBrowserSystem
from interface.cron_router import ICronRouter
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from interface.filesystem import IFileSystem
from interface.frontend_sink import IFrontendSink
from interface.gateway_system import IGatewaySystem
from interface.history_persistence import IHistoryPersistenceSystem
from interface.llm_profile_store import ILLMProfileStore
from interface.lsp_manager import ILSPManager
from interface.mcp_system import IMCPSystem
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager
from interface.subagent_orchestrator import ISubAgentOrchestrator
from interface.subprocess_runner import ISubprocessRunner
from interface.tool_discovery_system import IToolDiscoverySystem
from interface.tool_registry import IToolRegistry

if TYPE_CHECKING:
    from framework import AsyncSystem

    from system.context import RuntimeContext


def build_system_manifest(
    context: RuntimeContext,
) -> list[tuple[type[AsyncSystem], AsyncSystem]]:
    """Build fresh, ordered interface-slot and implementation pairs for Application."""
    # 装配入口例外：仅调用时导入具体实现，避免模块导入期间形成 Application 循环依赖。
    from abstract.mcp.system import MCPSystem
    from abstract.tools.discover import ToolDiscoverySystem
    from abstract.tools.registry import ToolRegistry
    from system.approval.system import ApprovalSystem
    from buildin_tools.browser.system import BrowserSystem
    from component.cron_router import CronRouter
    from component.dynamic_endpoints import DynamicEndpointSystem
    from entry.agent_sink import FrontendSink
    from gateway.session_manager import SessionManager
    from gateway.system import GatewaySystem
    from subagent.orchestrator import SubAgentOrchestrator
    from system.agentspace.service import AgentspaceService
    from system.llm_profile_store import LLMProfileStore
    from system.filesystem import FileSystem
    from system.history_persistence import HistoryPersistenceSystem
    from system.lsp import LSPManager
    from system.modality_capability import ModalityCapabilitySystem
    from system.runtime import RuntimeSystem
    from system.sandbox import Sandbox
    from system.session_metadata import SessionMetadataService
    from system.shell_manager import ShellManager
    from system.subprocess_utils import SubprocessRunner

    return [
        (IFileSystem, FileSystem()),
        (IRuntimeSystem, RuntimeSystem(context)),
        (IHistoryPersistenceSystem, HistoryPersistenceSystem()),
        (ISubprocessRunner, SubprocessRunner()),
        (ISandbox, Sandbox()),
        (IShellManager, ShellManager()),
        (IAgentspaceService, AgentspaceService()),
        (ILLMProfileStore, LLMProfileStore()),
        (ISessionMetadataService, SessionMetadataService()),
        (IApprovalSystem, ApprovalSystem()),
        (IFrontendSink, FrontendSink()),
        (IToolRegistry, ToolRegistry()),
        (ILSPManager, LSPManager()),
        (IBrowserSystem, BrowserSystem()),
        (IModalityCapabilitySystem, ModalityCapabilitySystem()),
        (ICronRouter, CronRouter()),
        (ISessionManager, SessionManager()),
        (ISubAgentOrchestrator, SubAgentOrchestrator()),
        (IDynamicEndpointSystem, DynamicEndpointSystem()),
        (IMCPSystem, MCPSystem()),
        (IToolDiscoverySystem, ToolDiscoverySystem()),
        (IGatewaySystem, GatewaySystem()),
    ]
