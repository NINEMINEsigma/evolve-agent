import { useCallback, useEffect, useMemo, useState } from "react";
import { Routes, Route } from "react-router-dom";
import { AnimatePresence } from "framer-motion";
import { useWebSocket } from "./hooks/useWebSocket";
import { useGlobalTooltip } from "./hooks/useGlobalTooltip";
import { useCharacterAvatarSync } from "./features/characterAvatars/useCharacterAvatarSync";
import Layout from "./components/Layout";
import ChatContextMenu from "./components/ChatContextMenu";
import TagEditor from "./components/TagEditor";
import SplashScreen from "./components/SplashScreen";
import { ConnectionDiagnosticsProvider } from "./context/ConnectionDiagnosticsContext";
import ErrorBoundary from "./components/ErrorBoundary";
import NoticeBanner from "./components/primitives/NoticeBanner";
import ConfirmationDialog from "./components/primitives/ConfirmationDialog";
import Agentspace from "./pages/Agentspace";
import { SessionInfo } from "./types";
import sessionActionLabels from "./constants/sessionActionLabels.json";

function ChatApp() {
  useGlobalTooltip();
  const ws = useWebSocket();
  useCharacterAvatarSync(ws.sessionId);
  const [showSplash, setShowSplash] = useState(true);
  const [onboardingReady, setOnboardingReady] = useState(false);
  const handleSplashFinish = useCallback(() => setShowSplash(false), []);
  const handleSplashExit = useCallback(() => setOnboardingReady(true), []);
  const [contextMenu, setContextMenu] = useState<{ x: number; y: number; sid: string } | null>(null);
  const [tagEditorSession, setTagEditorSession] = useState<SessionInfo | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SessionInfo | null>(null);
  const requestDeleteSession = useCallback((sid: string) => {
    const target = ws.sessions.find((item) => item.id === sid);
    if (!target || target.fixed_builtin) return;
    setDeleteTarget(target);
  }, [ws.sessions]);

  const handleContextMenu = useCallback((e: React.MouseEvent, sid: string) => {
    e.preventDefault();
    e.stopPropagation();
    setContextMenu({ x: e.clientX, y: e.clientY, sid });
  }, []);

  const diagnosticsValue = useMemo(() => ({
    pendingConfirm: ws.pendingConfirms[0] ?? null,
    ignoreStaleRef: ws.ignoreStaleRef,
    lastRecvAtRef: ws.lastRecvAtRef,
    lastPongAtRef: ws.lastPongAtRef,
    recvTick: ws.recvTick,
  }), [
    ws.pendingConfirms,
    ws.ignoreStaleRef,
    ws.lastRecvAtRef,
    ws.lastPongAtRef,
    ws.recvTick,
  ]);

  useEffect(() => {
    ws.fetchAllTags();
  }, []);

  return (
    <ErrorBoundary>
      {/* 正常内容始终渲染，开屏/骨架屏作为覆盖层 */}
      <div className="app">
        <ConnectionDiagnosticsProvider value={diagnosticsValue}>
          <Layout
            ws={ws}
            onContextMenu={handleContextMenu}
            contextMenuOpen={contextMenu !== null}
            onboardingReady={onboardingReady}
            blockingDialogOpen={tagEditorSession !== null || deleteTarget !== null}
          />
        </ConnectionDiagnosticsProvider>
        <ChatContextMenu
          contextMenu={contextMenu}
          onClose={() => setContextMenu(null)}
          sessions={ws.sessions}
          generatingTitleSessions={ws.generatingTitleSessions}
          generatingTagSessions={ws.generatingTagSessions}
          generatingSummarySessions={ws.generatingSummarySessions}
          terminatingSessions={ws.terminatingSessions}
          onAutoTitle={ws.autoTitleSession}
          onRename={ws.setRenamingSessionId}
          onAutoTag={ws.autoTagSession}
          onTogglePin={ws.togglePinSession}
          onEditTags={(sid) => setTagEditorSession(ws.sessions.find((s) => s.id === sid) || null)}
          onBranch={ws.branchSession}
          onTerminate={ws.terminateSession}
          onDelete={requestDeleteSession}
          onRegenerateSummary={ws.regenerateSummary}
        />
        <NoticeBanner
          notice={ws.operationNotice}
          onDismiss={ws.dismissOperationNotice}
        />
        {tagEditorSession && (
          <TagEditor
            session={tagEditorSession}
            allTags={ws.allTags}
            onClose={() => setTagEditorSession(null)}
            onSave={async (sid, tags) => {
              await ws.updateSessionTags(sid, tags);
              ws.fetchAllTags();
            }}
          />
        )}
        {deleteTarget && (
          <ConfirmationDialog
            title={sessionActionLabels.deleteTitle}
            message={sessionActionLabels.deleteMessage}
            confirmLabel={sessionActionLabels.deleteConfirm}
            cancelLabel={sessionActionLabels.cancel}
            onCancel={() => setDeleteTarget(null)}
            onConfirm={() => {
              const target = deleteTarget;
              setDeleteTarget(null);
              if (target) void ws.deleteSession(target.id);
            }}
          />
        )}
      </div>

      {/* 开屏动画覆盖层 */}
      <AnimatePresence mode="wait" onExitComplete={handleSplashExit}>
        {showSplash && (
          <SplashScreen key="splash" onFinish={handleSplashFinish} />
        )}
      </AnimatePresence>
    </ErrorBoundary>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<ChatApp />} />
      <Route path="/agentspace/*" element={<Agentspace />} />
    </Routes>
  );
}
