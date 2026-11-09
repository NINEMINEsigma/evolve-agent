import { useCallback, useEffect, useRef, useState, type ChangeEvent, type RefObject } from "react";
import RichInput from "./RichInput";
import TaskProgressPanel from "./TaskProgressPanel";
import InputMorph, { MorphItem } from "./InputMorph";
import RecorderButton from "./RecorderButton";
import ApprovalModeBadge from "./ApprovalModeBadge";
import PopupLayer from "./primitives/PopupLayer";
import type { PendingImage, PendingAudio, PendingVideo } from "../hooks/useWebSocket";
import type { ApprovalMode, ApprovalModeSyncStatus, AskAnswerItem, AskRequest, ConfirmRequest, InterruptStatus, TaskProgress } from "../types";
import type { InputTargetController } from "../features/inputTargets/types";
import targetLabels from "../features/inputTargets/inputTargetMessages.json";
import { escapeHtml } from "../utils";
import { DIMENSIONS } from "../constants/dimensions";
import { MAIN_INPUT_TARGET } from "../constants/inputTargets";
import { selectChatRenderRows, selectPendingMessageCount, useChatRuntimeStore } from "../features/chat/chatRuntimeStore";
import InputDeliveryNotices from "../features/inputTargets/InputDeliveryNotices";
import { isMainSessionBusyForToolCall, TOOL_CALL_REQUIREMENT_LABELS } from "../features/chat/toolCallRequirement";
import { useEdgeDrawer } from "../hooks/useEdgeDrawer";

// ── 左下功能组按钮间距（CSS .input-bar-actions-left gap 定值） ──
const ACTIONS_GAP = 6;
// 展开态固有宽度：7 按钮 × 单钮宽 + 6 间距（静态计算，防收起后振荡）
const EXPANDED_ACTIONS_WIDTH =
  7 * DIMENSIONS.INPUT_ACTION_BTN_WIDTH + 6 * ACTIONS_GAP;

// ── 模块级 SVG 图标常量：展开态按钮与菜单项复用同一引用 ──
const ICONS = {
  interrupt: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
      <rect x="6" y="6" width="12" height="12" rx="2" />
    </svg>
  ),
  disgust: <span className="disgust-emoji" role="img" aria-label="thumbs-down">👎</span>,
  upload: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4" />
      <polyline points="17 8 12 3 7 8" />
      <line x1="12" y1="3" x2="12" y2="15" />
    </svg>
  ),
  clipboard: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="8" y="3" width="8" height="4" rx="1" />
      <rect x="5" y="6" width="14" height="15" rx="2" />
    </svg>
  ),
  mic: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
      <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
      <line x1="12" y1="19" x2="12" y2="23" />
      <line x1="8" y1="23" x2="16" y2="23" />
    </svg>
  ),
  agentspace: (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z" />
      <path d="M10 13l4-4M14 9h-4v4" />
    </svg>
  ),
  resume: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
      <path d="M8 5v14l11-7z" />
    </svg>
  ),
  menu: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
      <line x1="3" y1="6" x2="21" y2="6" />
      <line x1="3" y1="12" x2="21" y2="12" />
      <line x1="3" y1="18" x2="21" y2="18" />
    </svg>
  ),
};

interface InputBarProps {
  forceExpanded?: boolean;
  uploading: boolean;
  archived: boolean;
  hasActiveProfile: boolean;
  sessionId: string;
  taskProgress: Record<string, TaskProgress>;
  onSend: () => void;
  onUpload: (e: ChangeEvent<HTMLInputElement>) => void;
  onUploadClick: () => Promise<void>;
  onInterrupt: () => void;
  interruptStatus: InterruptStatus;
  onDisgust: () => void;
  onResume: () => void;
  fileInputRef: RefObject<HTMLInputElement>;
  pendingImages: PendingImage[];
  onRemovePendingImage: (id: string) => void;
  onPasteImage: (file: File) => Promise<{ id: string; dataUrl: string } | null>;
  pendingAudios: PendingAudio[];
  onRemovePendingAudio: (id: string) => void;
  onPasteAudio: (file: File) => Promise<{ id: string; dataUrl: string } | null>;
  pendingVideos: PendingVideo[];
  onRemovePendingVideo: (id: string) => void;
  onPasteVideo: (file: File) => Promise<{ id: string; dataUrl: string } | null>;
  inputRef: RefObject<HTMLDivElement>;
  inputTargets: InputTargetController;
  onRefreshInputTargets: () => Promise<void>;
  onDeliveryImageClick: (src: string) => void;
  // multi-agent visibility
  agents: string[];
  // 工具交互队列（ask/confirm 变形）
  pendingAsks: AskRequest[];
  pendingConfirms: ConfirmRequest[];
  onRespondAsk: (ask: AskRequest, answers: AskAnswerItem[] | null) => void;
  onRespondConfirm: (confirm: ConfirmRequest, action: string, reason?: string) => void;
  // 审批模式
  approvalMode: ApprovalMode;
  approvalModeSyncStatus: ApprovalModeSyncStatus;
  approvalModelAvailable: boolean;
  approvalModelName: string;
  onSetApprovalMode: (mode: ApprovalMode) => void;
}

// ── 零测量静态判定 hook：按展开态固有宽度（常量）与视口比较，防收起后振荡 ──
function useActionsCollapsed() {
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    const check = () => {
      setCollapsed(
        EXPANDED_ACTIONS_WIDTH > window.innerWidth * DIMENSIONS.INPUT_ACTIONS_COLLAPSE_RATIO,
      );
    };
    check();
    window.addEventListener("resize", check);
    return () => window.removeEventListener("resize", check);
  }, []);
  return collapsed;
}

export default function InputBar({
  forceExpanded = false,
  uploading,
  archived,
  hasActiveProfile,
  sessionId,
  taskProgress,
  onSend,
  onUpload,
  onUploadClick,
  onInterrupt,
  interruptStatus,
  onDisgust,
  onResume,
  fileInputRef,
  pendingImages,
  onRemovePendingImage,
  onPasteImage,
  pendingAudios,
  onRemovePendingAudio,
  onPasteAudio,
  pendingVideos,
  onRemovePendingVideo,
  onPasteVideo,
  inputRef,
  inputTargets,
  onRefreshInputTargets,
  onDeliveryImageClick,
  agents,
  pendingAsks,
  pendingConfirms,
  onRespondAsk,
  onRespondConfirm,
  approvalMode,
  approvalModeSyncStatus,
  approvalModelAvailable,
  approvalModelName,
  onSetApprovalMode,
}: InputBarProps) {
  const { targetSessions, visibleCharacters, responseCharacters } = inputTargets.selection;
  const { targetOptions, setTargetSessions } = inputTargets;
  const runtime = useChatRuntimeStore();
  const input = runtime.draftHtml;
  const inputText = runtime.draftText;
  const pendingMessageCount = selectPendingMessageCount(runtime);
  const followMode = runtime.followMode;
  const chatEmpty = selectChatRenderRows(runtime).length === 0 && !runtime.processing;
  const setInput = useCallback((html: string) => {
    const current = useChatRuntimeStore.getState();
    current.setDraft(html, current.draftText);
  }, []);
  const setInputText = useCallback((text: string) => {
    const current = useChatRuntimeStore.getState();
    current.setDraft(current.draftHtml, text);
  }, []);
  const morphItem: MorphItem | null = pendingConfirms.length > 0
    ? { kind: "confirm", confirm: pendingConfirms[0] }
    : pendingAsks.length > 0
      ? { kind: "ask", ask: pendingAsks[0] }
      : null;
  const morphActive = morphItem !== null;
  const sendsToMain = targetSessions.length === 0 || targetSessions.includes("main");
  const requireToolCallHint = !sendsToMain
    ? TOOL_CALL_REQUIREMENT_LABELS.subagentHint
    : isMainSessionBusyForToolCall(runtime)
      ? TOOL_CALL_REQUIREMENT_LABELS.busyHint
      : TOOL_CALL_REQUIREMENT_LABELS.idleHint;
  const queueExtra = pendingConfirms.length + pendingAsks.length - (morphItem ? 1 : 0);

  // ask 分页草稿：按题保存纯文本草稿（当前题实时草稿在 RichInput，切页时写入字典）；
  // 按队首 ask 的 request_id 变化重置（连续多张表单时 morphActive 不经历 false）
  const [askDrafts, setAskDrafts] = useState<Record<number, string>>({});
  const [askPageIndex, setAskPageIndex] = useState(0);
  // ref 镜像：切页回调内同步读取草稿字典，避免闭包陈旧与 updater 延迟
  const askDraftsRef = useRef<Record<number, string>>({});
  const askIdRef = useRef<string | null>(null);
  const currentAskId = morphItem?.kind === "ask" ? morphItem.ask.request_id : null;
  useEffect(() => {
    if (currentAskId !== askIdRef.current) {
      askIdRef.current = currentAskId;
      askDraftsRef.current = {};
      setAskDrafts({});
      setAskPageIndex(0);
    }
  }, [currentAskId]);

  // 分页切换：把当前题实时草稿存入字典，再恢复目标题草稿（无则清空）
  const goToQuestion = useCallback((next: number) => {
    const current = useChatRuntimeStore.getState();
    askDraftsRef.current = { ...askDraftsRef.current, [askPageIndex]: current.draftText };
    setAskDrafts(askDraftsRef.current);
    const targetDraft = askDraftsRef.current[next];
    setInput(targetDraft ?? "");
    setInputText(targetDraft ?? "");
    setAskPageIndex(next);
  }, [askPageIndex, setInput, setInputText]);

  // 草稿暂存：进入变形时清空输入框供回答/理由使用，退出变形（队列排空）时还原；
  // 会话切换时丢弃暂存，防止旧会话草稿还原进新会话
  const draftRef = useRef<{ html: string; text: string } | null>(null);
  const prevSessionRef = useRef(sessionId);
  useEffect(() => {
    if (prevSessionRef.current !== sessionId) {
      prevSessionRef.current = sessionId;
      draftRef.current = null;
      return;
    }
    if (morphActive) {
      if (draftRef.current === null) {
        draftRef.current = { html: input, text: inputText };
        if (input) setInput("");
        if (inputText) setInputText("");
      }
    } else if (draftRef.current !== null) {
      setInput(draftRef.current.html);
      setInputText(draftRef.current.text);
      draftRef.current = null;
    }
  }, [morphActive, sessionId, input, inputText, setInput]);

  // ── 功能组收起判定 ──
  const collapsed = useActionsCollapsed();

  // ── 菜单状态 ──
  const [actionsMenu, setActionsMenu] = useState<{ x: number; y: number } | null>(null);
  const [recordingActive, setRecordingActive] = useState(false);
  const [inputFocused, setInputFocused] = useState(false);
  const menuBtnRef = useRef<HTMLButtonElement>(null);
  const surfaceRef = useRef<HTMLDivElement>(null);
  const handleRecordingStateChange = useCallback((isRecording: boolean) => {
    setRecordingActive(isRecording);
  }, []);

  // ── 焦点实况核对 ──
  // 变形结束时 InputMorph 会连同聚焦中的按钮一起卸载，浏览器不派发 blur，
  // 事件驱动的 inputFocused 将永久卡在 true，抽屉被钉住而无法收回底部。
  // 每次渲染后以 DOM 焦点实况核对，静默失焦立即纠正。
  useEffect(() => {
    if (!inputFocused) return;
    const active = document.activeElement;
    if (active instanceof Element && surfaceRef.current?.contains(active)) return;
    setInputFocused(false);
  });
  const hasSubagents = targetOptions.length > 1;
  const showTargetSessions = hasSubagents || targetSessions.length !== 1 || targetSessions[0] !== MAIN_INPUT_TARGET;

  // 非空普通单Agent输入栏固定使用底部停靠位置；没有必须常驻显示的交互时，启用独立热区控制的三态抽屉。
  // 空会话保留原有的居中完整输入栏，不参与自动隐藏；空闲且位于聊天底部时自动展开，离底后恢复收缩。
  // ask/审批变形同样遵循三态抽屉规则（不位于底部或不聚焦输入框时收起），不再常驻展开。
  const hasPendingAttachments = pendingImages.length > 0 || pendingAudios.length > 0 || pendingVideos.length > 0;
  const inputBarBottomDocked = !archived
    && !chatEmpty
    && hasActiveProfile
    && agents.length === 0
    && !hasSubagents;
  const inputBarAutoHide = inputBarBottomDocked
    && !hasPendingAttachments
    && !uploading
    && !recordingActive
    && pendingMessageCount === 0
    && !actionsMenu;
  const inputBarAtBottom = followMode === "following";
  const inputDrawer = useEdgeDrawer({
    active: inputBarAutoHide,
    pinned: forceExpanded || inputFocused || (inputBarAutoHide && inputBarAtBottom),
  });

  if (archived) return null;

  const handlePasteClipboard = async () => {
    if (morphActive) return;
    if (!navigator?.clipboard?.readText) return;
    try {
      const text = await navigator.clipboard.readText();
      if (!text) return;
      const escaped = escapeHtml(text);
      const separator = input && !/\s$/.test(input) ? "\n" : "";
      setInput(input + separator + escaped);
    } catch {
      // 忽略剪贴板权限或读取失败
    }
  };

  const toggleTarget = (id: string) => {
    const selected = new Set(targetSessions);
    if (selected.has(id)) {
      selected.delete(id);
      if (selected.size === 0) {
        selected.add("main");
      }
    } else {
      selected.add(id);
    }
    setTargetSessions(Array.from(selected));
  };

  // ── 菜单按钮 toggle：拦截冒泡避免 PopupLayer outside-mousedown 先关闭，再切菜单 ──
  const handleMenuToggle = () => {
    setActionsMenu((prev) => {
      if (prev) return null;
      const rect = menuBtnRef.current?.getBoundingClientRect();
      return rect ? { x: rect.left, y: rect.top - 8 } : null;
    });
  };

  // ── 菜单项数据 ──
  const actionItems = [
    { key: "interrupt", label: interruptStatus === "interrupting" ? "正在中断..." : "中断当前 Agent 工作", icon: ICONS.interrupt, disabled: interruptStatus === "interrupting", action: onInterrupt },
    { key: "disgust", label: "表达强烈不满", icon: ICONS.disgust, disabled: false, action: onDisgust },
    { key: "upload", label: "添加附件", icon: ICONS.upload, disabled: uploading || morphActive, action: onUploadClick },
    { key: "clipboard", label: "粘贴系统剪贴板", icon: ICONS.clipboard, disabled: morphActive, action: handlePasteClipboard },
    { key: "mic", label: "点击开始录音", icon: ICONS.mic, disabled: morphActive || uploading, action: undefined },
    { key: "agentspace", label: "打开 Agentspace 编辑器", icon: ICONS.agentspace, disabled: false, action: () => window.open("/agentspace", "_blank") },
    { key: "resume", label: "恢复工具链执行", icon: ICONS.resume, disabled: morphActive, action: onResume },
  ];

  return (
    <footer
      className={[
        "input-bar",
        inputBarBottomDocked ? "input-bar-bottom" : "",
        inputBarAutoHide ? `input-bar-auto-hide input-bar-drawer-${inputDrawer.phase}` : "",
        inputBarBottomDocked && !inputBarAutoHide ? "input-bar-docked" : "",
        morphActive ? "input-bar-morph-active" : "",
        actionsMenu ? "input-bar-menu-open" : "",
      ].filter(Boolean).join(" ")}
      data-tour="input-bar"
      onFocusCapture={(event) => {
        const target = event.target;
        if (target instanceof Element && target.closest(".input-bar-drawer-surface")) {
          setInputFocused(true);
        }
      }}
      onBlurCapture={(event) => {
        const nextFocused = event.relatedTarget;
        const remainsInSurface = nextFocused instanceof Element
          && event.currentTarget.contains(nextFocused)
          && Boolean(nextFocused.closest(".input-bar-drawer-surface"));
        if (!remainsInSurface) setInputFocused(false);
      }}
    >
      {inputBarAutoHide && (
        <button
          type="button"
          className={`input-bar-hotzone input-bar-hotzone-${inputDrawer.phase}`}
          aria-label={morphActive ? "有待处理的提问/审批，展开输入栏" : "展开输入栏"}
          aria-expanded={inputDrawer.phase === "open"}
          title={morphActive ? "有待处理的提问/审批" : "展开输入栏"}
          {...inputDrawer.hotzoneProps}
          onFocus={inputDrawer.hotzoneProps.onMouseEnter}
          /* 点击时输入面仍处于 hidden/peek 变形态（位于 .chat-area-container 底缘之下），
             裸 focus() 会触发浏览器聚焦滚动，把 overflow:hidden 的容器连同整个会话区
             向上推、抽屉展开后再逐帧钳制回弹；preventScroll 阻断该滚动即可。 */
          onClick={() => inputRef.current?.focus({ preventScroll: true })}
        >
          <span className="input-bar-hotzone-glint" aria-hidden />
          {morphActive && queueExtra > 0 && (
            <span className="input-bar-hotzone-badge" aria-hidden>+{queueExtra}</span>
          )}
          {morphActive && (
            <span className="input-bar-hotzone-morph-dot" aria-hidden />
          )}
        </button>
      )}

      <div
        ref={surfaceRef}
        className="input-bar-drawer-surface"
        data-tour="input-surface"
        {...(inputBarAutoHide ? inputDrawer.drawerProps : {})}
      >
        {!chatEmpty && (
          <TaskProgressPanel
            taskProgress={taskProgress}
          />
        )}
        
        <div className="input-bar-inner">
        {morphItem && (
          <InputMorph
            item={morphItem}
            queueExtra={queueExtra}
            inputText={inputText}
            drafts={morphItem.kind === "ask" ? askDrafts : {}}
            onGoToQuestion={goToQuestion}
            onRespondAsk={onRespondAsk}
            onRespondConfirm={onRespondConfirm}
          />
        )}
        {pendingMessageCount > 0 && (
          <div className="input-pending-badge" title={`${pendingMessageCount} 条消息已排队，等待后端确认消费方式`}>
            ⏳ {pendingMessageCount}
          </div>
        )}
        {showTargetSessions && (
          <div className="input-target-row">
            {targetOptions.map((opt) => {
              const active = targetSessions.includes(opt.id);
              const tooltip = `${opt.name} · 当前消息${active ? "将会" : "不会"}发送至该会话`;
              return (
              <button
                key={opt.id}
                type="button"
                className={`input-target-chip ${active ? "active" : ""} input-target-chip-${opt.id === "main" ? "main" : "running"}`}
                onClick={() => toggleTarget(opt.id)}
                data-tooltip={tooltip}
                title={opt.name}
              >
                <span className="input-target-chip-dot" />
                {opt.name}
              </button>
              );
            })}
          </div>
        )}
        {inputTargets.blockedReason && <div className="input-target-status" role="status">
          <span>{inputTargets.blockedReason}</span>
          <button type="button" onClick={() => void onRefreshInputTargets()}>{targetLabels.retry}</button>
        </div>}
        {agents.length > 0 && (
          <div className="input-agent-row">
            {agents.map((agent) => {
              const isVisible = visibleCharacters.includes(agent) || visibleCharacters.includes("all-agents");
              const isResponse = responseCharacters.includes(agent);
              const stateLabel = isResponse ? "需响应" : isVisible ? "仅可见" : "不可见";
              const stateClass = isResponse ? "state-response" : isVisible ? "state-visible" : "state-none";
              return (
                <button
                  key={agent}
                  type="button"
                  className={`input-agent-chip ${stateClass}`}
                  onClick={() => inputTargets.toggleAgentState(agent)}
                  data-tooltip={`${agent} · ${stateLabel}`}
                >
                  <span className="input-agent-chip-dot" />
                  {agent}
                </button>
              );
            })}
          </div>
        )}
        
        <InputDeliveryNotices onImageClick={onDeliveryImageClick} />
        {/* ── 上行：输入区独占整行 ── */}
        <RichInput
          ref={inputRef}
          value={input}
          onChange={(html, text) => {
            useChatRuntimeStore.getState().setDraft(html, text);
          }}
          onSend={morphActive ? () => {} : onSend}
          onPasteImage={onPasteImage}
          onRemoveImage={onRemovePendingImage}
          pendingImages={pendingImages}
          onPasteAudio={onPasteAudio}
          onRemoveAudio={onRemovePendingAudio}
          pendingAudios={pendingAudios}
          onPasteVideo={onPasteVideo}
          onRemoveVideo={onRemovePendingVideo}
          pendingVideos={pendingVideos}
          disabled={!hasActiveProfile}
          placeholder={
            morphItem
              ? morphItem.kind === "ask"
                ? "输入回答..."
                : "输入拒绝理由（可选）..."
              : hasActiveProfile
                ? "Send message to agent..."
                : "请先在模型配置中新建/选择一个配置"
          }
        />
        <input
          ref={fileInputRef}
          type="file"
          className="file-input-hidden"
          onChange={onUpload}
          multiple
          disabled={uploading}
        />
        
        {/* ── 下行：左组功能按键 + 右组上下文徽章 | 发送 ── */}
        <div className="input-bar-actions">
          <div className="input-bar-actions-left">
            {collapsed ? (
              <button
                ref={menuBtnRef}
                className="input-tool-btn"
                data-tooltip="功能菜单"
                type="button"
                onMouseDown={(e) => e.stopPropagation()}
                onClick={handleMenuToggle}
              >
                {ICONS.menu}
              </button>
            ) : (
              <>
                <button
                  className="interrupt-btn"
                  onClick={onInterrupt}
                  data-tooltip={interruptStatus === "interrupting" ? "正在中断..." : "中断当前 Agent 工作"}
                  type="button"
                  disabled={interruptStatus === "interrupting"}
                >
                  {interruptStatus === "interrupting" ? (
                    <span className="interrupt-spinner" aria-label="interrupting">⏳</span>
                  ) : (
                    ICONS.interrupt
                  )}
                </button>
                <button
                  className="disgust-btn"
                  onClick={onDisgust}
                  data-tooltip="表达强烈不满（工具调用将被拒绝）"
                  type="button"
                >
                  {ICONS.disgust}
                </button>
                <button
                  className="input-tool-btn"
                  data-tooltip="添加附件"
                  type="button"
                  onClick={onUploadClick}
                  disabled={uploading || morphActive}
                >
                  {ICONS.upload}
                </button>
                <button
                  className="input-tool-btn"
                  data-tooltip="粘贴系统剪贴板"
                  type="button"
                  onClick={handlePasteClipboard}
                  disabled={morphActive}
                >
                  {ICONS.clipboard}
                </button>
                <RecorderButton
                  onRecordingComplete={(file) => onPasteAudio(file)}
                  onRecordingStateChange={handleRecordingStateChange}
                  disabled={morphActive || uploading}
                />
                <button
                  className="input-tool-btn"
                  data-tooltip="打开 Agentspace 编辑器"
                  type="button"
                  onClick={() => window.open("/agentspace", "_blank")}
                >
                  {ICONS.agentspace}
                </button>
                <button
                  className="resume-btn"
                  onClick={onResume}
                  data-tooltip="恢复工具链执行"
                  type="button"
                  disabled={morphActive}
                >
                  {ICONS.resume}
                </button>
              </>
            )}
          </div>
          
          <div className="input-bar-actions-right" data-tour="approval-mode">
            <ApprovalModeBadge
              className="input-approval-mode"
              mode={approvalMode}
              syncStatus={approvalModeSyncStatus}
              approvalModelAvailable={approvalModelAvailable}
              approvalModelName={approvalModelName}
              onSetApprovalMode={onSetApprovalMode}
            />
            <button
              className="require-tool-call-btn"
              type="button"
              aria-label={TOOL_CALL_REQUIREMENT_LABELS.label}
              aria-pressed={runtime.requireToolCall}
              data-tooltip={`${TOOL_CALL_REQUIREMENT_LABELS.label} · ${requireToolCallHint}`}
              disabled={!hasActiveProfile || morphActive || runtime.sessionId !== sessionId}
              onClick={() => runtime.setRequireToolCall(!runtime.requireToolCall)}
            >
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M14.7 6.3a5 5 0 0 0-6.4 6.4L3 18l3 3 5.3-5.3a5 5 0 0 0 6.4-6.4L15 12l-3-3 2.7-2.7Z" />
              </svg>
            </button>
            <button className="send-btn" onClick={onSend} disabled={morphActive || !hasActiveProfile} type="button">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
                <line x1="12" y1="19" x2="12" y2="5" />
                <polyline points="5 12 12 5 19 12" />
              </svg>
            </button>
          </div>
        </div>
        </div>
      </div>
      
      {/* ── 功能组收起菜单（PopupLayer 承载，向上弹出） ── */}
      {actionsMenu && (
        <PopupLayer
          position={actionsMenu}
          className="input-actions-menu"
          style={{ transform: "translateY(-100%)" }}
          onClose={() => setActionsMenu(null)}
        >
          {actionItems.map((item) => {
            // 录音项特殊处理：包 RecorderButton 本体（内部已含 button，不可再嵌 button）
            if (item.key === "mic") {
              return (
                <div
                  key={item.key}
                  className="input-action-menu-item"
                  onMouseDown={(e) => e.stopPropagation()}
                >
                  <RecorderButton
                    onRecordingComplete={(file) => onPasteAudio(file)}
                    onRecordingStateChange={handleRecordingStateChange}
                    disabled={item.disabled}
                  />
                  <span>{item.label}</span>
                </div>
              );
            }
            return (
              <button
                key={item.key}
                className="input-action-menu-item"
                type="button"
                disabled={item.disabled}
                onClick={() => {
                  if (item.action) item.action();
                  setActionsMenu(null);
                }}
              >
                <span className="input-action-menu-icon">{item.icon}</span>
                <span>{item.label}</span>
              </button>
            );
          })}
        </PopupLayer>
      )}
    </footer>
  );
}
