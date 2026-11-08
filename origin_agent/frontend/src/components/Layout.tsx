import { useCallback, useEffect, useRef, useState } from "react";
import Sidebar from "./Sidebar";
import Header from "./Header";
import Lightbox from "./Lightbox";
import SessionLockOverlay from "./SessionLockOverlay";
import OnboardingTour from "./OnboardingTour";
import PerformanceTelemetryDialog from "./PerformanceTelemetryDialog";
import NoticeBanner from "./primitives/NoticeBanner";
import CommandMenu from "./CommandMenu";
import SessionExportDialog from "../features/sessionExport/SessionExportDialog";
import { useSessionExport } from "../features/sessionExport/useSessionExport";
import type { WebSocketState } from "../hooks/useWebSocket";
import { STORAGE_KEYS } from "../constants/storage";
import { COLLOQUY_SID, NO_CHARACTER_SELECTION } from "../constants/session";
import { DIMENSIONS } from "../constants/dimensions";
import { usePersistentState } from "../hooks/usePersistentState";
import { usePersistentSessionState } from "../hooks/usePersistentSessionState";
import { useResizable } from "../hooks/useResizable";
import { useSessionStage } from "../hooks/useSessionStage";
import { useSessionChatStyle } from "../hooks/useSessionChatStyle";
import { useChatRuntimeStore } from "../features/chat/chatRuntimeStore";
import { TAB_REGISTRY } from "../features/tabs/registry";
import { useTabSystem } from "../features/tabs/useTabSystem";
import TabRail from "../features/tabs/TabRail";
import TabRailFooter from "../features/tabs/TabRailFooter";
import TabStage from "../features/tabs/TabStage";
import { TabDataProvider } from "../features/tabs/TabDataContext";
import type { TabRenderContext } from "../features/tabs/registry";
import { useOnboardingTour } from "../features/onboarding/useOnboardingTour";
import visualMessages from "../constants/sessionVisualMessages.json";

const onboardingTabs = TAB_REGISTRY.map(({ id, title }) => ({ id, title }));

interface LayoutProps {
  ws: WebSocketState;
  onContextMenu: (e: React.MouseEvent, sid: string) => void;
  contextMenuOpen: boolean;
  onboardingReady: boolean;
  blockingDialogOpen: boolean;
}

export default function Layout({ ws, onContextMenu, contextMenuOpen, onboardingReady, blockingDialogOpen }: LayoutProps) {
  const [lightboxSrc, setLightboxSrc] = useState<string | null>(null);
  const [onboardingNotice, setOnboardingNotice] = useState<string | null>(null);
  const [pageVisible, setPageVisible] = useState(() => document.visibilityState === "visible");
  useEffect(() => {
    const update = () => setPageVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  const [commandMenuOpen, setCommandMenuOpen] = useState(false);
  const [performanceTelemetryOpen, setPerformanceTelemetryOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = usePersistentState(STORAGE_KEYS.SIDEBAR_COLLAPSED, false);
  const [targetSessions, setTargetSessions] = usePersistentSessionState<string[]>(
    STORAGE_KEYS.TARGET_SESSIONS, ws.sessionId, ["main"]);
  const [visibleCharacters, setVisibleCharacters] = usePersistentSessionState<string[]>(
    STORAGE_KEYS.VISIBLE_CHARACTERS, ws.sessionId, ["all-agents"]);
  const [responseCharacters, setResponseCharacters] = usePersistentSessionState<string[]>(
    STORAGE_KEYS.RESPONSE_CHARACTERS, ws.sessionId, []);
  const previousRosterRef = useRef<{ sessionId: string; names: Set<string> } | null>(null);
  useEffect(() => {
    if (!ws.sessionId || ws.agents.length === 0) return;
    const previous = previousRosterRef.current;
    const names = new Set(ws.agents);
    previousRosterRef.current = { sessionId: ws.sessionId, names };
    if (!previous || previous.sessionId !== ws.sessionId) return;
    const retired = new Set([...previous.names].filter((name) => !names.has(name)));
    if (retired.size === 0) return;
    const clean = (selection: string[]) => {
      const filtered = selection.filter((name) => !retired.has(name));
      if (filtered.length === selection.length) return selection;
      return filtered.length ? filtered : [NO_CHARACTER_SELECTION];
    };
    setVisibleCharacters(clean);
    setResponseCharacters(clean);
  }, [ws.sessionId, ws.agents, setVisibleCharacters, setResponseCharacters]);

  const [stagePaused, setStagePaused] = usePersistentSessionState<boolean>(
    STORAGE_KEYS.STAGE_PAUSED, ws.sessionId, false);
  const [chatStylePaused, setChatStylePaused] = usePersistentSessionState<boolean>(
    STORAGE_KEYS.CHAT_STYLE_PAUSED, ws.sessionId, false);

  const exportProcessing = useChatRuntimeStore((state) => state.processing);
  const [exportNotice, setExportNotice] = useState<string | null>(null);
  useEffect(() => setExportNotice(null), [ws.sessionId]);
  const exportDisabled = !ws.sessionId || !ws.isReady || ws.sessionLocked;
  const sessionExport = useSessionExport({
    sessionId: ws.sessionId, processing: exportProcessing, disabled: exportDisabled,
    stagePaused, chatStylePaused, onNotice: setExportNotice,
  });
  const stageState = useSessionStage(ws.sessionId, stagePaused);
  const chatStyleState = useSessionChatStyle(ws.sessionId, chatStylePaused);
  const stageStatusText = stagePaused ? visualMessages.paused
    : stageState.status === "error" ? visualMessages.stageError
      : stageState.status === "ready" ? stageState.error ? visualMessages.entryCheckUnavailable : visualMessages.enabled
        : visualMessages.notConfigured;
  const chatStyleStatusText = chatStylePaused ? visualMessages.paused
    : chatStyleState.status === "error" ? visualMessages.styleLoadError
      : chatStyleState.status === "ready"
        ? chatStyleState.entryError ? visualMessages.entryCheckUnavailable
          : chatStyleState.updateError ? visualMessages.styleUpdateUnavailable : visualMessages.enabled
        : visualMessages.notConfigured;

  const [activeSubagentId, setActiveSubagentId] = usePersistentSessionState<string | null>(
    STORAGE_KEYS.ACTIVE_SUBAGENT_ID, ws.sessionId, null);
  const [sidebarWidth, setSidebarWidth] = usePersistentState<number>(
    STORAGE_KEYS.SIDEBAR_WIDTH, DIMENSIONS.SIDEBAR_DEFAULT);
  const sidebarResize = useResizable({
    width: sidebarWidth,
    setWidth: setSidebarWidth,
    min: DIMENSIONS.SIDEBAR_MIN,
    max: DIMENSIONS.SIDEBAR_MAX,
    direction: "left",
  });

  const prevSubagentIdsRef = useRef<Record<string, Set<string>>>({});
  const [isMobile, setIsMobile] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia(`(max-width: ${DIMENSIONS.MOBILE_BREAKPOINT}px)`);
    setIsMobile(mq.matches);
    if (mq.matches) setSidebarCollapsed(true);
    const onChange = (e: MediaQueryListEvent) => {
      setIsMobile(e.matches);
      if (e.matches) setSidebarCollapsed(true);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    const currentIds = new Set(Object.keys(ws.subagentSessions));
    const prevIds = prevSubagentIdsRef.current[ws.sessionId] || new Set();
    prevSubagentIdsRef.current[ws.sessionId] = currentIds;

    const hasRemoval = Array.from(prevIds).some((id) => !currentIds.has(id));
    if (!hasRemoval) return;

    setTargetSessions((prev) => {
      const activeIds = new Set(["main", ...Object.keys(ws.subagentSessions)]);
      const cleaned = prev.filter((id) => activeIds.has(id));
      if (cleaned.length === 0 || !cleaned.includes("main")) return ["main"];
      return cleaned;
    });
  }, [ws.sessionId, ws.subagentSessions]);

  const onToggleAgentState = (agentName: string) => {
    let curVisible = visibleCharacters.includes("all-agents") ? ws.agents : [...visibleCharacters];
    let curResponse = [...responseCharacters];
    const vis = curVisible.includes(agentName);
    const res = curResponse.includes(agentName);

    if (!vis && !res) {
      curVisible.push(agentName);
      curResponse = curResponse.filter((a) => a !== agentName);
    } else if (vis && !res) {
      if (!curResponse.includes(agentName)) curResponse.push(agentName);
    } else {
      curVisible = curVisible.filter((a) => a !== agentName);
      curResponse = curResponse.filter((a) => a !== agentName);
    }
    const allVisible = ws.agents.length > 0 && ws.agents.every((a) => curVisible.includes(a));
    const newVisible = allVisible ? ["all-agents"] : curVisible;
    setVisibleCharacters(newVisible);
    setResponseCharacters(curResponse);
  };

  const handleToggleMessageVisibility = useCallback((messageId: string, agentName: string) => {
    const msg = useChatRuntimeStore.getState().contentByRowId[messageId];
    if (msg == null || typeof msg.messageIndex !== "number") return;
    let curVisible = [...(msg.visibleCharacters || ["all-agents"])] as string[];
    let curResponse = [...(msg.responseCharacters || [])];
    if (curVisible.includes("all-agents")) {
      curVisible = ws.agents.length > 0 ? [...ws.agents] : curVisible.filter((a) => a !== "all-agents");
    }
    const vis = curVisible.includes(agentName);
    const res = curResponse.includes(agentName);
    if (!vis && !res) {
      curVisible.push(agentName);
      curResponse = curResponse.filter((a) => a !== agentName);
    } else if (vis && !res) {
      if (!curResponse.includes(agentName)) curResponse.push(agentName);
    } else {
      curVisible = curVisible.filter((a) => a !== agentName);
      curResponse = curResponse.filter((a) => a !== agentName);
    }
    const allVisible = ws.agents.length > 0 && ws.agents.every((a) => curVisible.includes(a));
    const newVisible = allVisible ? ["all-agents"] : curVisible;
    ws.updateMessageVisibility(messageId, newVisible);
    useChatRuntimeStore.setState((state) => ({
      contentByRowId: {
        ...state.contentByRowId,
        [messageId]: { ...msg, visibleCharacters: newVisible, responseCharacters: curResponse },
      },
    }));
  }, [ws.agents, ws.updateMessageVisibility]);

  const currentSession = ws.sessions.find((session) => session.id === ws.sessionId);
  const currentSessionArchived = currentSession?.status === "archived";
  const sessionTitle = ws.sessionId === COLLOQUY_SID
    ? "随意聊聊"
    : currentSession?.title || "未命名会话";

  const tabSystem = useTabSystem(ws);
  const onboarding = useOnboardingTour({
    ready: ws.isReady && pageVisible,
    sessionId: ws.sessionId,
    locked: ws.sessionLocked,
    busy: exportProcessing,
    hasPendingInteraction: ws.pendingAsks.length > 0 || ws.pendingConfirms.length > 0,
    blocked: contextMenuOpen || blockingDialogOpen || !!lightboxSrc || performanceTelemetryOpen || sessionExport.isOpen,
    commandMenuOpen,
    archived: currentSessionArchived,
    isMobile,
    activeTab: tabSystem.activeTab,
    enabledTabs: tabSystem.enabledTabs,
  }, { switchTab: tabSystem.switchTab, onNotice: setOnboardingNotice }, onboardingReady);
  const onboardingRun = onboarding.run !== null;
  const effectiveSidebarCollapsed = onboardingRun
    ? onboarding.presentation.expandSidebar ? false : isMobile ? true : sidebarCollapsed
    : sidebarCollapsed;
  const tabRenderContext: TabRenderContext = {
    ws,
    inputTourPinned: onboarding.presentation.expandInput,
    activeTab: tabSystem.activeTab,
    siteStatus: tabSystem.siteStatus,
    fileChanges: tabSystem.fileChanges,
    goals: tabSystem.goals,
    sessionId: ws.sessionId,
    targetSessions,
    setTargetSessions,
    visibleCharacters,
    responseCharacters,
    onToggleAgentState,
    onToggleMessageVisibility: handleToggleMessageVisibility,
    setLightboxSrc,
    currentSessionArchived,
    stageState,
    chatStyleCssText: chatStyleState.cssText,
    chatStyleStatus: chatStyleState.status,
    chatStyleReloadKey: chatStyleState.reloadKey,
    activeSubagentId,
    setActiveSubagentId,
  };

  const commandMenu = (
    <CommandMenu
      open={commandMenuOpen}
      onOpenChange={setCommandMenuOpen}
      onReplayOnboarding={onboarding.requestReplay}
      onboardingDisabled={!onboarding.canReplay}
      onboardingDisabledReason={onboarding.replayDisabledReason}
      sessionExportDisabled={exportDisabled || exportProcessing || sessionExport.busy}
      onOpenSessionExport={sessionExport.open}
      onOpenPerformanceTelemetry={() => setPerformanceTelemetryOpen(true)}
      stagePaused={stagePaused}
      onToggleStagePaused={() => setStagePaused((v) => !v)}
      stageStatusText={stageStatusText}
      chatStylePaused={chatStylePaused}
      onToggleChatStylePaused={() => setChatStylePaused((v) => !v)}
      chatStyleStatusText={chatStyleStatusText}
    />
  );
  const tabRailFooter = (
    <TabRailFooter
      commandMenu={commandMenu}
    />
  );
  const previewBlocked = performanceTelemetryOpen || !!lightboxSrc || onboardingRun
    || contextMenuOpen || sessionExport.isOpen || commandMenuOpen;

  return (
    <div className="app-layout">
      <Header
        status={ws.status}
        sessionId={ws.sessionId}
        sessionTitle={sessionTitle}
        tokenUsage={ws.tokenUsage}
        contextTokens={ws.contextTokens}
        llmMaxContextTokens={ws.llmMaxContextTokens}
        sidebarCollapsed={effectiveSidebarCollapsed}
        onToggleSidebar={() => setSidebarCollapsed((v) => !v)}
        agents={ws.agents}
        isMobile={isMobile}
        llmProfiles={ws.llmProfiles}
        modelMenuBlocked={performanceTelemetryOpen || !!lightboxSrc || onboardingRun || sessionExport.isOpen || commandMenuOpen}
      />
      <div className="app-body">
        <Sidebar
          collapsed={effectiveSidebarCollapsed}
          isMobile={isMobile}
          sessions={ws.sessions}
          sessionId={ws.sessionId}
          searchQuery={ws.searchQuery}
          setSearchQuery={ws.setSearchQuery}
          allTags={ws.allTags}
          mergeMode={ws.mergeMode}
          selectedForMerge={ws.selectedForMerge}
          onToggleMergeMode={() => {
            ws.setMergeMode(!ws.mergeMode);
            ws.setSelectedForMerge(new Set());
          }}
          onToggleMergeSelect={ws.toggleMergeSelect}
          onNewChat={ws.newChat}
          onEnterColloquy={ws.enterColloquy}
          onSwitchSession={ws.switchSession}
          onContextMenu={onContextMenu}
          contextMenuOpen={contextMenuOpen}
          renamingSessionId={ws.renamingSessionId}
          setRenamingSessionId={ws.setRenamingSessionId}
          renameSession={ws.renameSession}
          onMergeSessions={(sources) => {
            ws.mergeSessions(sources);
            ws.setMergeMode(false);
            ws.setSelectedForMerge(new Set());
          }}
          sidebarItems={ws.sidebarItems}
          expandedClusters={ws.expandedClusters}
          toggleCluster={ws.toggleCluster}
          isReady={ws.isReady}
          width={sidebarWidth}
          isResizing={sidebarResize.isResizing}
          onResizePointerDown={sidebarResize.onPointerDown}
          forcePin={onboarding.presentation.expandSidebar}
        />

        {isMobile && !effectiveSidebarCollapsed && (
          <div className="sidebar-backdrop" onClick={() => setSidebarCollapsed(true)} />
        )}

        <div className="main-content">
          <div className="tab-body">
            {ws.sessionLocked ? (
              <SessionLockOverlay onRetry={ws.retryConnect} />
            ) : (
              <TabDataProvider
                activeTab={tabSystem.activeTab}
                sessionId={ws.sessionId}
                currentSessionArchived={currentSessionArchived}
              >
                <TabStage
                  tabs={TAB_REGISTRY}
                  activeTab={tabSystem.activeTab}
                  renderContext={tabRenderContext}
                />
                <TabRail
                  tabs={TAB_REGISTRY}
                  activeTab={tabSystem.activeTab}
                  enabledTabs={tabSystem.enabledTabs}
                  onSwitch={tabSystem.switchTab}
                  renderContext={tabRenderContext}
                  previewBlocked={previewBlocked}
                  footer={tabRailFooter}
                />
              </TabDataProvider>
            )}
          </div>
        </div>
      </div>

      {lightboxSrc && (
        <Lightbox src={lightboxSrc} onClose={() => setLightboxSrc(null)} />
      )}

      {performanceTelemetryOpen && (
        <PerformanceTelemetryDialog onClose={() => setPerformanceTelemetryOpen(false)} />
      )}

      {sessionExport.isOpen && !ws.sessionLocked && <SessionExportDialog controller={sessionExport} />}
      {exportNotice && !sessionExport.isOpen && (
        <div className="session-export-notice">
          <NoticeBanner notice={{ kind: "error", message: exportNotice }} onDismiss={() => setExportNotice(null)} />
        </div>
      )}

      {onboardingNotice && (
        <div className="onboarding-notice">
          <NoticeBanner notice={{ kind: "error", message: onboardingNotice }} onDismiss={() => setOnboardingNotice(null)} />
        </div>
      )}
      <OnboardingTour
        controller={onboarding}
        isMobile={isMobile}
        archived={currentSessionArchived}
        tabs={onboardingTabs}
      />
    </div>
  );
}
