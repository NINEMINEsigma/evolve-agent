import { SessionInfo } from "../types";
import PopupLayer from "./primitives/PopupLayer";

interface ChatContextMenuProps {
  contextMenu: { x: number; y: number; sid: string } | null;
  onClose: () => void;
  sessions: SessionInfo[];
  generatingTitleSessions: Set<string>;
  generatingTagSessions: Set<string>;
  generatingSummarySessions: Set<string>;
  terminatingSessions: Set<string>;
  onAutoTitle: (sid: string) => void;
  onRename: (sid: string) => void;
  onAutoTag: (sid: string) => void;
  onTogglePin: (sid: string) => void;
  onEditTags: (sid: string) => void;
  onBranch: (sid: string) => void;
  onTerminate: (sid: string) => void;
  onDelete: (sid: string) => void;
  onRegenerateSummary: (sid: string) => void;
}

export default function ChatContextMenu({
  contextMenu,
  onClose,
  sessions,
  generatingTitleSessions,
  generatingTagSessions,
  generatingSummarySessions,
  terminatingSessions,
  onAutoTitle,
  onRename,
  onAutoTag,
  onTogglePin,
  onEditTags,
  onBranch,
  onTerminate,
  onDelete,
  onRegenerateSummary,
}: ChatContextMenuProps) {
  if (!contextMenu) return null;

  const session = sessions.find((s) => s.id === contextMenu.sid);
  const fixedBuiltin = session?.fixed_builtin === true;

  return (
    <PopupLayer
      position={{ x: contextMenu.x, y: contextMenu.y }}
      onClose={onClose}
      className="context-menu"
    >
      <ContextMenuItem
        disabled={generatingTitleSessions.has(contextMenu.sid)}
        onClick={() => { onClose(); onAutoTitle(contextMenu.sid); }}
        label={generatingTitleSessions.has(contextMenu.sid) ? "⏳ 命名中..." : "自动命名"}
      />
      <ContextMenuItem
        onClick={() => { onClose(); onRename(contextMenu.sid); }}
        label="重命名"
      />
      <ContextMenuItem
        disabled={generatingTagSessions.has(contextMenu.sid)}
        onClick={() => { onClose(); onAutoTag(contextMenu.sid); }}
        label={generatingTagSessions.has(contextMenu.sid) ? "⏳ 生成标签中..." : "自动标签"}
      />
      <ContextMenuItem
        onClick={() => { onClose(); onTogglePin(contextMenu.sid); }}
        label={session?.pinned ? "取消收藏" : "收藏"}
      />
      <ContextMenuItem
        onClick={() => { onClose(); onEditTags(contextMenu.sid); }}
        label="编辑标签"
      />
      <SessionLifecycleItem
        session={session}
        fixedBuiltin={fixedBuiltin}
        sid={contextMenu.sid}
        terminating={terminatingSessions.has(contextMenu.sid)}
        generatingSummary={generatingSummarySessions.has(contextMenu.sid)}
        onClose={onClose}
        onBranch={onBranch}
        onTerminate={onTerminate}
        onRegenerateSummary={onRegenerateSummary}
      />
      {!fixedBuiltin && (
        <>
          <div className="context-menu-separator" />
          <ContextMenuItem
            danger
            onClick={() => { onClose(); onDelete(contextMenu.sid); }}
            label="删除会话"
          />
        </>
      )}
    </PopupLayer>
  );
}

function ContextMenuItem({
  label,
  onClick,
  disabled,
  danger,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
}) {
  return (
    <div
      className={`context-menu-item ${disabled ? "context-menu-item-disabled" : ""} ${danger ? "context-menu-item-danger" : ""}`}
      onClick={() => { if (!disabled) onClick(); }}
    >
      {label}
    </div>
  );
}

function SessionLifecycleItem({
  session,
  fixedBuiltin,
  sid,
  terminating,
  generatingSummary,
  onClose,
  onBranch,
  onTerminate,
  onRegenerateSummary,
}: {
  session?: SessionInfo;
  fixedBuiltin: boolean;
  sid: string;
  terminating: boolean;
  generatingSummary: boolean;
  onClose: () => void;
  onBranch: (sid: string) => void;
  onTerminate: (sid: string) => void;
  onRegenerateSummary: (sid: string) => void;
}) {
  if (!session || fixedBuiltin) return null;
  if (session.status === "archived") {
    return (
      <>
        <ContextMenuItem
          onClick={() => { onClose(); onBranch(sid); }}
          label="继续此会话"
        />
        <ContextMenuItem
          disabled={generatingSummary}
          onClick={() => { if (!generatingSummary) { onClose(); onRegenerateSummary(sid); } }}
          label={generatingSummary ? "⏳ 生成摘要中..." : "重新生成摘要"}
        />
      </>
    );
  }
  return (
    <ContextMenuItem
      disabled={terminating}
      onClick={() => { if (!terminating) { onClose(); onTerminate(sid); } }}
      label={terminating ? "⏳ 终结中..." : "终结"}
    />
  );
}