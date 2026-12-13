import ChatArea from "../../components/ChatArea";
import CronCountdown from "../../components/CronCountdown";
import SubagentCountdown from "../../components/SubagentCountdown";
import InputBar from "../../components/InputBar";
import type { TabRenderContext } from "./registry";
import { SingleChatPrimaryContext } from "../chat/MessageRoleTags";

/**
 * Chat tab content layer. Wraps the existing ChatArea component tree as-is;
 * ChatArea, countdown strips and InputBar live inside the chat tab and
 * hide together with it (mounted, never unmounted by tab switches).
 */
export default function ChatTab({ ctx }: { ctx: TabRenderContext }) {
  const { ws } = ctx;

  const primary = ws.isReady && !ws.isMultiAgent ? ws.primaryAgentName : null;
  const content = (
    <div className="chat-tab">
      <ChatArea
        archived={ctx.currentSessionArchived}
        onImageClick={ctx.setLightboxSrc}
        onEditMessage={ws.editMessage}
        onDeleteMessages={ws.deleteMessages}
        onDeleteSingleMessage={ws.deleteSingleMessage}
        onRegenerateResponse={ws.regenerateResponse}
        onDropFiles={ws.handleFileUpload}
        agents={ws.agents}
        onToggleMessageVisibility={ctx.onToggleMessageVisibility}
        stageState={ctx.stageState}
        chatStyleCssText={ctx.chatStyleCssText}
        chatStyleStatus={ctx.chatStyleStatus}
        chatStyleReloadKey={ctx.chatStyleReloadKey}
      >
        <CronCountdown cronTasks={ws.cronTasks} />

        <SubagentCountdown
          subagentSessions={ws.subagentSessions}
          idleCountdown={ws.subagentIdleCountdown}
        />

        <InputBar
          forceExpanded={ctx.inputTourPinned}
          uploading={ws.uploading}
          archived={ctx.currentSessionArchived}
          hasActiveProfile={!!ws.llmProfiles?.activeProfile || !!ws.inputTargets.blockedReason}
          sessionId={ws.sessionId}
          taskProgress={ws.taskProgress}
          onSend={ws.send}
          onDeliveryImageClick={ctx.setLightboxSrc}
          onUpload={ws.handleFileInputChange}
          onUploadClick={ws.handleUploadClick}
          onInterrupt={ws.interrupt}
          interruptStatus={ws.interruptStatus}
          onDisgust={ws.disgust}
          onResume={ws.resume}
          fileInputRef={ws.fileInputRef}
          pendingImages={ws.pendingImages}
          onRemovePendingImage={ws.removePendingImage}
          onPasteImage={ws.handlePasteImages}
          pendingAudios={ws.pendingAudios}
          onRemovePendingAudio={ws.removePendingAudio}
          onPasteAudio={ws.handlePasteAudios}
          pendingVideos={ws.pendingVideos}
          onRemovePendingVideo={ws.removePendingVideo}
          onPasteVideo={ws.handlePasteVideos}
          inputRef={ws.inputRef}
          inputTargets={ws.inputTargets}
          agents={ws.agents}
          pendingAsks={ws.pendingAsks}
          pendingConfirms={ws.pendingConfirms}
          onRespondAsk={ws.respondAsk}
          onRespondConfirm={ws.respondConfirm}
          approvalMode={ws.approvalMode}
          approvalModeSyncStatus={ws.approvalModeSyncStatus}
          approvalModelAvailable={ws.approvalModelAvailable}
          approvalModelName={ws.approvalModelName}
          onSetApprovalMode={ws.setApprovalMode}
        />
      </ChatArea>
    </div>
  );
  return <SingleChatPrimaryContext.Provider value={primary}>{content}</SingleChatPrimaryContext.Provider>;
}
