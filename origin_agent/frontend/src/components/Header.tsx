import { useCallback, useEffect, useId, useRef, useState } from "react";
import ModelProfileMenu from "./ModelProfileMenu";
import SessionIdentity from "./SessionIdentity";
import ContextProgressBadge from "./ContextProgressBadge";
import type { AgentUsageItem } from "../features/usage/usageSnapshot";
import ConnectionStatusLight from "./ConnectionStatusLight";
import type { LlmProfileManager } from "../hooks/useLlmProfiles";
import { useChatRuntimeStore } from "../features/chat/chatRuntimeStore";
import dreamMemoryMessages from "../constants/dreamMemoryMessages.json";

interface HeaderProps {
  status: string;
  sessionReady: boolean;
  sessionId: string;
  sessionTitle: string;
  tokenUsage: number | null;
  agentUsage: readonly AgentUsageItem[];
  isMultiAgent: boolean;
  primaryAgentName: string | null;
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
  agents?: string[];
  isMobile?: boolean;
  llmProfiles?: LlmProfileManager;
  modelMenuBlocked?: boolean;
}

export default function Header({
  status,
  sessionReady,
  sessionId,
  sessionTitle,
  tokenUsage,
  agentUsage,
  isMultiAgent,
  primaryAgentName,
  sidebarCollapsed,
  onToggleSidebar,
  isMobile = false,
  llmProfiles,
  modelMenuBlocked = false,
}: HeaderProps) {
  const reviewingMemory = useChatRuntimeStore((state) => sessionReady && state.sessionId === sessionId
    && state.mainSessionActivity?.phase === "reviewing_memory");
  const primaryUsage = agentUsage.find((item) => item.characterName === primaryAgentName);
  const usageKey = JSON.stringify([sessionId, primaryAgentName, isMultiAgent, agentUsage.map((item) => item.characterName)]);
  return (
    <header className="app-header" data-tour="header">
      <div className="header-session-area">
        {isMobile && (
          <button
            className="sidebar-toggle"
            onClick={onToggleSidebar}
            data-tooltip={sidebarCollapsed ? "展开侧栏" : "收起侧栏"}
            aria-label={sidebarCollapsed ? "展开侧栏" : "收起侧栏"}
          >
            {sidebarCollapsed ? (
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M9 18l6-6-6-6" />
              </svg>
            ) : (
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M15 18l-6-6 6-6" />
              </svg>
            )}
          </button>
        )}
        <SessionIdentity title={sessionTitle} sessionId={sessionId} />
      </div>
      <div className="header-trapezoid">
        {primaryUsage && <ContextProgressBadge
          key={usageKey}
          characterName={primaryUsage.characterName}
          usage={primaryUsage.usage}
          tokenUsage={tokenUsage}
          tooltipItems={isMultiAgent ? agentUsage : undefined}
        />}
        {reviewingMemory && (
          <span className="dream-memory-status" role="status" aria-label={dreamMemoryMessages.reviewing}
            data-tooltip={dreamMemoryMessages.reviewing}>
            <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor"
              strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 4v16M9 4a3 3 0 0 0-3 3v1a3 3 0 0 0-2 5.2A3 3 0 0 0 6 18a3 3 0 0 0 6 1 3 3 0 0 0 6-1 3 3 0 0 0 2-4.8A3 3 0 0 0 18 8V7a3 3 0 0 0-6-1 3 3 0 0 0-3-2Z" />
              <path d="M6 8v2m12-2v2M6 18v-2m12 2v-2" />
            </svg>
          </span>
        )}
        <HeaderPill
          status={status}
          llmModelName={llmProfiles?.activeProfile?.model ?? ""}
          llmProfiles={llmProfiles}
          modelMenuBlocked={modelMenuBlocked}
        />
        <ConnectionStatusLight status={status} />
      </div>
    </header>
  );
}

function HeaderPill({ status, llmModelName, llmProfiles, modelMenuBlocked = false }: {
  status: string;
  llmModelName: string;
  llmProfiles?: LlmProfileManager;
  modelMenuBlocked?: boolean;
}) {
  const [menuSession, setMenuSession] = useState<string | null>(null);
  const anchorRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();
  const sid = llmProfiles?.sessionId ?? "";
  const menuOpen = menuSession !== null && menuSession === sid && !modelMenuBlocked;
  const closeMenu = useCallback(() => setMenuSession(null), []);
  useEffect(() => { setMenuSession(null); }, [sid, modelMenuBlocked]);

  const profileLabel = llmProfiles?.selectionStatus === "loading"
    ? "读取中…"
    : llmProfiles?.selectionStatus === "error"
      ? "读取失败"
      : llmProfiles?.activeProfileName || llmModelName || "未配置";

  return (
    <div data-tour="model-selection" className={`header-pill ${menuOpen ? "header-pill--menu-open" : ""} ${status === "已断开" || status === "连接失败 — 已达到最大重试次数" ? "disconnected" : status.startsWith("重连中") ? "reconnecting" : ""}`}>
      {llmProfiles ? (
        <button
          type="button"
          ref={anchorRef}
          className="pill-profile-button"
          aria-expanded={menuOpen}
          aria-controls={menuId}
          aria-label={`${profileLabel}，选择当前会话待用模型`}
          disabled={modelMenuBlocked || !sid}
          onClick={() => setMenuSession((previous) => previous === sid ? null : sid)}
        >
          {profileLabel}
        </button>
      ) : (
        <span className="pill-profile-label">{profileLabel}</span>
      )}
      {llmProfiles && <ModelProfileMenu open={menuOpen} anchorRef={anchorRef} manager={llmProfiles} onClose={closeMenu} />}
    </div>
  );
}
