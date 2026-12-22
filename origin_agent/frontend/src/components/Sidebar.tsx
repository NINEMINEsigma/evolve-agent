import { useCallback, useEffect, useState, useRef } from "react";
import { Virtuoso, type VirtuosoHandle } from "react-virtuoso";
import { SessionInfo, SessionCluster, SidebarItem } from "../types";
import { formatTime } from "../utils";
import { useEdgeDrawer } from "../hooks/useEdgeDrawer";
import { SID_SHORT_LEN } from "../constants/session";
import { DIMENSIONS } from "../constants/dimensions";
import { getRelatedSessions } from "../utils/sessionRelations";

interface SidebarProps {
  collapsed?: boolean;
  isMobile?: boolean;
  sessions: SessionInfo[];
  sessionId: string;
  searchQuery: string;
  setSearchQuery: (q: string) => void;
  allTags: string[];
  mergeMode: boolean;
  selectedForMerge: Set<string>;
  onToggleMergeMode: () => void;
  onToggleMergeSelect: (sid: string) => void;
  onNewChat: () => void;
  onEnterColloquy: () => void;
  onSwitchSession: (sid: string) => void;
  onContextMenu: (e: React.MouseEvent, sid: string) => void;
  renamingSessionId: string | null;
  setRenamingSessionId: (sid: string | null) => void;
  renameSession: (sid: string, title: string) => void;
  onMergeSessions: (sources: string[]) => void;
  contextMenuOpen: boolean;
  sidebarItems: SidebarItem[];
  expandedClusters: Set<string>;
  toggleCluster: (id: string) => void;
  isReady: boolean;
  width?: number;
  isResizing?: boolean;
  onResizePointerDown?: (e: React.PointerEvent<HTMLElement>) => void;
  forcePin?: boolean;
}

function sessionLabel(s: SessionInfo) {
  return s.title || s.id.slice(0, SID_SHORT_LEN) + "...";
}

function buildTooltip(s: SessionInfo): string {
  const parts: string[] = [];
  parts.push(`ID: ${s.id}`);
  parts.push(`时间: ${formatTime(s.last_activity_at || s.created_at)}`);
  if (s.status === "archived") parts.push("状态: 已归档");
  if (s.tags?.length) parts.push(`标签: ${s.tags.join(", ")}`);
  return parts.join("\n");
}

function RelatedSessionShortcut({
  session,
  kind,
  onSwitchSession,
}: {
  session: SessionInfo;
  kind: "parent" | "continuation";
  onSwitchSession: (sid: string) => void;
}) {
  const isParent = kind === "parent";
  return (
    <button
      className={`relation-shortcut ${isParent ? "relation-shortcut-parent" : "relation-shortcut-continuation"}`}
      data-tooltip={isParent ? "当前会话继承自此会话" : "继承自当前会话"}
      onClick={(e) => {
        if (e.ctrlKey || e.metaKey) {
          window.open(`/?session=${session.id}`, "_blank");
          return;
        }
        e.stopPropagation();
        onSwitchSession(session.id);
      }}
      onAuxClick={(e) => {
        if (e.button === 1) {
          e.preventDefault();
          e.stopPropagation();
          window.open(`/?session=${session.id}`, "_blank");
        }
      }}
    >
      <span className="relation-shortcut-title">{sessionLabel(session)}</span>
    </button>
  );
}

function SessionListItem({
  session: s,
  sessionId,
  sessions,
  mergeMode,
  selectedForMerge,
  onToggleMergeSelect,
  onSwitchSession,
  onContextMenu,
  renamingSessionId,
  setRenamingSessionId,
  renameSession,
  indent = 0,
}: {
  session: SessionInfo;
  sessionId: string;
  sessions: SessionInfo[];
  mergeMode: boolean;
  selectedForMerge: Set<string>;
  onToggleMergeSelect: (sid: string) => void;
  onSwitchSession: (sid: string) => void;
  onContextMenu: (e: React.MouseEvent, sid: string) => void;
  renamingSessionId: string | null;
  setRenamingSessionId: (sid: string | null) => void;
  renameSession: (sid: string, title: string) => void;
  indent?: number;
}) {
  const isArchived = s.status === "archived";
  const submittedRef = useRef(false);
  const canSelectForMerge = mergeMode && isArchived;
  const current = sessions.find((cs) => cs.id === sessionId);
  const isParentOfCurrent = current?.parents?.includes(s.id) ?? false;
  const isContinuationOfCurrent = current?.continuations.includes(s.id) ?? false;
  const relationTooltip = isParentOfCurrent
    ? "当前会话继承自此会话"
    : isContinuationOfCurrent
      ? "继承自当前会话"
      : undefined;

  return (
    <div
      data-tooltip={relationTooltip || buildTooltip(s)}
      className={`session-item ${s.id === sessionId ? "active" : ""} ${isArchived ? "archived" : ""} ${isParentOfCurrent ? "parent-session" : ""} ${isContinuationOfCurrent ? "continuation-session" : ""} ${mergeMode && !isArchived ? "merge-unavailable" : ""} ${mergeMode && selectedForMerge.has(s.id) ? "merge-selected" : ""}`}
      style={{ paddingLeft: DIMENSIONS.TREE_INDENT + indent }}
      onClick={(e) => {
        if (e.ctrlKey || e.metaKey) {
          window.open(`/?session=${s.id}`, "_blank");
          return;
        }
        if (canSelectForMerge) onToggleMergeSelect(s.id);
        else if (!mergeMode) onSwitchSession(s.id);
      }}
      onAuxClick={(e) => {
        if (e.button === 1) {
          e.preventDefault();
          window.open(`/?session=${s.id}`, "_blank");
        }
      }}
      onContextMenu={(e) => {
        if (!mergeMode) onContextMenu(e, s.id);
      }}
    >
      {mergeMode && (
        isArchived ? (
          <span
            className={`merge-checkbox-custom ${selectedForMerge.has(s.id) ? "checked" : ""}`}
            onClick={(e) => {
              e.stopPropagation();
              onToggleMergeSelect(s.id);
            }}
            role="checkbox"
            aria-checked={selectedForMerge.has(s.id)}
          >
            {selectedForMerge.has(s.id) && (
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="20 6 9 17 4 12" />
              </svg>
            )}
          </span>
        ) : (
          <span className="merge-checkbox-custom disabled" data-tooltip="未归档会话不可合并" />
        )
      )}
      {renamingSessionId === s.id ? (
        <input
          className="session-rename-input"
          defaultValue={s.title || ""}
          autoFocus
          onFocus={(e) => e.target.select()}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              submittedRef.current = true;
              renameSession(s.id, (e.target as HTMLInputElement).value);
            } else if (e.key === "Escape") {
              e.preventDefault();
              submittedRef.current = true;
              setRenamingSessionId(null);
            }
          }}
          onBlur={(e) => {
            if (submittedRef.current) return;
            const val = e.target.value.trim();
            if (val !== (s.title || "")) {
              renameSession(s.id, val);
            } else {
              setRenamingSessionId(null);
            }
          }}
          onClick={(e) => e.stopPropagation()}
        />
      ) : (
        <span className="session-item-title">
          {s.pinned && <span className="pinned-mark" data-tooltip="已收藏">★</span>}
          {sessionLabel(s)}
        </span>
      )}
      {!mergeMode && (
        <button
          className="session-item-more"
          onClick={(e) => {
            e.stopPropagation();
            onContextMenu(e, s.id);
          }}
          data-tooltip="更多操作"
        >
          ⋮
        </button>
      )}
    </div>
  );
}

function ClusterItem({
  cluster,
  expanded,
  sessionId,
  sessions,
  mergeMode,
  selectedForMerge,
  onToggle,
  onToggleMergeSelect,
  onSwitchSession,
  onContextMenu,
  renamingSessionId,
  setRenamingSessionId,
  renameSession,
}: {
  cluster: SessionCluster;
  expanded: boolean;
  sessionId: string;
  sessions: SessionInfo[];
  mergeMode: boolean;
  selectedForMerge: Set<string>;
  onToggle: () => void;
  onToggleMergeSelect: (sid: string) => void;
  onSwitchSession: (sid: string) => void;
  onContextMenu: (e: React.MouseEvent, sid: string) => void;
  renamingSessionId: string | null;
  setRenamingSessionId: (sid: string | null) => void;
  renameSession: (sid: string, title: string) => void;
}) {
  const hasActive = cluster.members.some((m) => m.id === sessionId);
  const activeIndex = cluster.members.findIndex((m) => m.id === sessionId);
  const currentSession = sessions.find((s) => s.id === sessionId);
  const { parents: parentSessions, continuations: continuationSessions } = getRelatedSessions(currentSession, sessions);
  const virtuosoRef = useRef<VirtuosoHandle>(null);
  const maxListHeight = DIMENSIONS.CLUSTER_MAX_VISIBLE_ITEMS * DIMENSIONS.CLUSTER_MEMBER_HEIGHT;
  const [measuredListHeight, setMeasuredListHeight] = useState<number | null>(null);
  const [atTop, setAtTop] = useState(true);
  const [atBottom, setAtBottom] = useState(false);
  const totalListHeight = measuredListHeight ?? cluster.members.length * DIMENSIONS.CLUSTER_MEMBER_HEIGHT;
  const listHeight = Math.min(maxListHeight, totalListHeight);
  const isScrollable = totalListHeight > maxListHeight;

  useEffect(() => {
    setMeasuredListHeight(null);
  }, [cluster.members.length]);

  useEffect(() => {
    if (expanded) return;
    setAtTop(true);
    setAtBottom(false);
  }, [expanded]);

  useEffect(() => {
    if (!expanded || activeIndex < 0) return;
    virtuosoRef.current?.scrollIntoView({ index: activeIndex, align: "center", behavior: "auto" });
  }, [activeIndex, cluster.id, expanded]);

  const handleListHeightChanged = useCallback((height: number) => {
    if (!Number.isFinite(height) || height <= 0) return;
    setMeasuredListHeight((previous) => (previous === height ? previous : height));
  }, []);

  return (
    <div className={`cluster ${hasActive ? "cluster-active" : ""}`}>
      <div
        className={`cluster-item ${hasActive ? "cluster-item-active" : ""}`}
        onClick={onToggle}
        data-tooltip={`${cluster.members.length} 个会话`}
      >
        <span className="cluster-title">
          {cluster.pinned && <span className="pinned-mark" data-tooltip="已收藏">★</span>}
          {cluster.title}
        </span>
        <span className="cluster-count">{cluster.members.length}</span>
      </div>
      {expanded && (
        <div className="cluster-members">
          <Virtuoso
            ref={virtuosoRef}
            className="cluster-members-list"
            style={{ height: listHeight }}
            data={cluster.members}
            computeItemKey={(_index, member) => member.id}
            initialTopMostItemIndex={activeIndex >= 0 ? { index: activeIndex, align: "center" } : 0}
            itemContent={(_index, s) => (
              <div>
                <SessionListItem
                  session={s}
                  sessionId={sessionId}
                  sessions={sessions}
                  mergeMode={mergeMode}
                  selectedForMerge={selectedForMerge}
                  onToggleMergeSelect={onToggleMergeSelect}
                  onSwitchSession={onSwitchSession}
                  onContextMenu={onContextMenu}
                  renamingSessionId={renamingSessionId}
                  setRenamingSessionId={setRenamingSessionId}
                  renameSession={renameSession}
                  indent={4}
                />
                {s.id === sessionId && (parentSessions.length > 0 || continuationSessions.length > 0) && (
                  <div className="relation-shortcuts">
                    {parentSessions.map((parent) => (
                      <RelatedSessionShortcut
                        key={`parent:${parent.id}`}
                        session={parent}
                        kind="parent"
                        onSwitchSession={onSwitchSession}
                      />
                    ))}
                    {continuationSessions.map((continuation) => (
                      <RelatedSessionShortcut
                        key={`continuation:${continuation.id}`}
                        session={continuation}
                        kind="continuation"
                        onSwitchSession={onSwitchSession}
                      />
                    ))}
                  </div>
                )}
              </div>
            )}
            totalListHeightChanged={handleListHeightChanged}
            atTopStateChange={(value) => setAtTop(value)}
            atBottomStateChange={(value) => setAtBottom(value)}
          />
          {isScrollable && !atTop && (
            <div className="cluster-scroll-fade cluster-scroll-fade-top" aria-hidden="true" />
          )}
          {isScrollable && !atBottom && (
            <div className="cluster-scroll-fade cluster-scroll-fade-bottom" aria-hidden="true">
              <span className="cluster-scroll-hint">
                <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="6 9 12 15 18 9" />
                </svg>
                还有更多
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function Sidebar({
  collapsed,
  sessions,
  sessionId,
  searchQuery,
  setSearchQuery,
  allTags,
  mergeMode,
  selectedForMerge,
  onToggleMergeMode,
  onToggleMergeSelect,
  onNewChat,
  onEnterColloquy,
  onSwitchSession,
  onContextMenu,
  renamingSessionId,
  setRenamingSessionId,
  renameSession,
  onMergeSessions,
  contextMenuOpen,
  sidebarItems,
  expandedClusters,
  toggleCluster,
  isMobile,
  isReady,
  width,
  isResizing,
  onResizePointerDown,
  forcePin,
}: SidebarProps) {
  const [searchFocused, setSearchFocused] = useState(false);
  const drawer = useEdgeDrawer({
    active: !isMobile,
    pinned: contextMenuOpen || !!forcePin || searchFocused || renamingSessionId !== null,
  });
  const currentSession = sessions.find((s) => s.id === sessionId);
  const { parents: parentSessions, continuations: continuationSessions } = getRelatedSessions(currentSession, sessions);
  const asideClassName = isMobile
    ? `sidebar ${collapsed ? "collapsed" : ""}`
    : `sidebar drawer-${drawer.phase}`;
  const showResizeHandle = !isMobile && !collapsed && onResizePointerDown;
  return (
    <>
      {!isMobile && <div className="sidebar-hotzone" {...drawer.hotzoneProps} />}
      <aside
        data-tour="sidebar"
        className={asideClassName}
        style={width != null && !collapsed ? { width } : undefined}
        {...(isMobile ? {} : drawer.drawerProps)}
      >      <div className="sidebar-header">
        <div className="sidebar-toolbar">
          <div className="sidebar-search">
            <textarea
              className="search-input"
              rows={1}
              placeholder="Search chats..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onFocus={() => setSearchFocused(true)}
              onBlur={() => setSearchFocused(false)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) e.preventDefault();
              }}
            />
            {(searchFocused || searchQuery) && allTags.length > 0 && (
              <div className="search-tag-cloud">
                {allTags.map((t) => {
                  const active = searchQuery.toLowerCase().trim() === t.toLowerCase();
                  return (
                    <button
                      key={t}
                      className={`search-tag-btn ${active ? 'active' : ''}`}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => setSearchQuery(active ? '' : t)}
                    >
                      {t}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
          <button
            className={`icon-btn ${mergeMode ? 'active' : ''} ${searchFocused ? 'toolbar-btn-hidden' : ''}`}
            onClick={onToggleMergeMode}
            data-tooltip={mergeMode ? '退出多选' : '多选合并'}
            aria-label={mergeMode ? '退出多选' : '多选合并'}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="5" width="6" height="6" rx="1" />
              <rect x="3" y="13" width="6" height="6" rx="1" />
              <line x1="13" y1="7" x2="21" y2="7" />
              <line x1="13" y1="17" x2="21" y2="17" />
            </svg>
          </button>
          <button
            className={`icon-btn ${searchFocused ? 'toolbar-btn-hidden' : ''}`}
            onClick={onNewChat}
            data-tooltip="新建会话"
            aria-label="新建会话"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 20h9" />
              <path d="M16.5 3.5a2.121 2.121 0 1 1 3 3L7 19l-4 1 1-4 12.5-12.5z" />
            </svg>
          </button>
          <button
            className={`colloquy-btn ${searchFocused ? 'toolbar-btn-hidden' : ''} ${currentSession?.fixed_builtin ? 'active' : ''}`}
            onClick={onEnterColloquy}
            data-tooltip="随意聊聊"
            aria-label="随意聊聊"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
          </button>
        </div>
      </div>
      <div className="session-list">
        {sidebarItems.length === 0 ? (
          isReady ? (
            <div className="session-empty">无匹配会话</div>
          ) : (
            Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="skeleton-item skeleton-session" />
            ))
          )
        ) : (
          sidebarItems.map((item) =>
            item.kind === "cluster" ? (
              <ClusterItem
                key={item.cluster.id}
                cluster={item.cluster}
                expanded={expandedClusters.has(item.cluster.id)}
                sessionId={sessionId}
                sessions={sessions}
                mergeMode={mergeMode}
                selectedForMerge={selectedForMerge}
                onToggle={() => toggleCluster(item.cluster.id)}
                onToggleMergeSelect={onToggleMergeSelect}
                onSwitchSession={onSwitchSession}
                onContextMenu={onContextMenu}
                renamingSessionId={renamingSessionId}
                setRenamingSessionId={setRenamingSessionId}
                renameSession={renameSession}
              />
            ) : (
              <div key={item.session.id}>
                <SessionListItem
                  session={item.session}
                  sessionId={sessionId}
                  sessions={sessions}
                  mergeMode={mergeMode}
                  selectedForMerge={selectedForMerge}
                  onToggleMergeSelect={onToggleMergeSelect}
                  onSwitchSession={onSwitchSession}
                  onContextMenu={onContextMenu}
                  renamingSessionId={renamingSessionId}
                  setRenamingSessionId={setRenamingSessionId}
                  renameSession={renameSession}
                />
                {item.session.id === sessionId && (parentSessions.length > 0 || continuationSessions.length > 0) && (
                  <div className="relation-shortcuts">
                    {parentSessions.map((parent) => (
                      <RelatedSessionShortcut
                        key={`parent:${parent.id}`}
                        session={parent}
                        kind="parent"
                        onSwitchSession={onSwitchSession}
                      />
                    ))}
                    {continuationSessions.map((continuation) => (
                      <RelatedSessionShortcut
                        key={`continuation:${continuation.id}`}
                        session={continuation}
                        kind="continuation"
                        onSwitchSession={onSwitchSession}
                      />
                    ))}
                  </div>
                )}
              </div>
            )
          )
        )}
      </div>
      {mergeMode && (
        <div className="merge-bar">
          <span className="merge-count-badge">已选 {selectedForMerge.size}</span>
          <button
            className="merge-btn"
            disabled={selectedForMerge.size < 2}
            data-tooltip={selectedForMerge.size < 2 ? "请至少选择 2 个已归档会话" : "合并为新的延续会话"}
            onClick={() => { onMergeSessions(Array.from(selectedForMerge)); }}
          >
            合并延续
          </button>
          <span className="merge-hint">仅已归档会话可合并</span>
        </div>
      )}
      {showResizeHandle && (
        <div
          className={`sidebar-resize-handle ${isResizing ? "dragging" : ""}`}
          onPointerDown={onResizePointerDown}
          data-tooltip="拖拽调整侧边栏宽度"
        />
      )}
    </aside>
    </>
  );
}