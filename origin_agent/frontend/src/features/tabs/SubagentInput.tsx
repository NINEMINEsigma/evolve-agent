import { useCallback, useEffect, useRef, useState } from "react";
import RichInput from "../../components/RichInput";
import { useInputMedia, type AddMessageFn } from "../../hooks/useUploadManager";
import type { WebSocketState } from "../../hooks/useWebSocket";
import { extractContentBlocks } from "../../utils";
import { selectPendingMessageCount, useChatRuntimeStore } from "../chat/chatRuntimeStore";
import InputDeliveryNotices from "../inputTargets/InputDeliveryNotices";
import labels from "../inputTargets/inputTargetMessages.json";

interface SubagentInputProps {
  active: boolean;
  parentId: string;
  targetId: string;
  targetName: string;
  blocked: ReturnType<WebSocketState["getSubagentInputBlock"]>;
  onSend: WebSocketState["sendSubagentMessage"];
  onRetry: WebSocketState["refreshInputTargets"];
  onImageClick: (src: string) => void;
}

export default function SubagentInput(props: SubagentInputProps) {
  const [opened, setOpened] = useState(props.active);
  useEffect(() => {
    if (props.active) setOpened(true);
  }, [props.active]);
  // 保留已打开的输入栏草稿；未打开的子会话不挂载编辑器。
  return props.active || opened ? <SubagentComposer {...props} /> : null;
}

function SubagentComposer({ active, parentId, targetId, targetName, blocked, onSend, onRetry, onImageClick }: SubagentInputProps) {
  const inputRef = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState("");
  const [mediaError, setMediaError] = useState("");
  const reportMediaError = useCallback<AddMessageFn>((role, content) => {
    if (role === "error" && typeof content === "string") setMediaError(content);
  }, []);
  const media = useInputMedia(reportMediaError);
  const pendingCount = useChatRuntimeStore((state) => active ? selectPendingMessageCount(state, targetId) : 0);
  const send = () => {
    if (!active || blocked) return;
    const blocks = extractContentBlocks(inputRef.current, media.pendingImages, media.pendingAudios, media.pendingVideos);
    if (!onSend(parentId, targetId, blocks)) return;
    setDraft("");
    setMediaError("");
    media.clearInputMedia();
  };
  const placeholder = `${labels.subagentPlaceholder} ${targetName}`;
  return (
    <footer className="subagent-input" hidden={!active}>
      <div className="input-bar-inner">
        {active && <InputDeliveryNotices targetId={targetId} onImageClick={onImageClick} />}
        {blocked && (
          <div className="subagent-input-status" role="status">
            <span>{labels.subagentInputBlock[blocked]}</span>
            {blocked === "error" && <button type="button" onClick={() => void onRetry()}>{labels.retry}</button>}
          </div>
        )}
        {mediaError && <div className="subagent-input-status" role="status">{mediaError}</div>}
        <RichInput
          ref={inputRef}
          value={draft}
          onChange={setDraft}
          onSend={send}
          onPasteImage={media.handlePasteImages}
          onRemoveImage={media.removePendingImage}
          pendingImages={media.pendingImages}
          onPasteAudio={media.handlePasteAudios}
          onRemoveAudio={media.removePendingAudio}
          pendingAudios={media.pendingAudios}
          onPasteVideo={media.handlePasteVideos}
          onRemoveVideo={media.removePendingVideo}
          pendingVideos={media.pendingVideos}
          disabled={!active || blocked !== null}
          preloadMentions={false}
          placeholder={placeholder}
        />
        <div className="input-bar-actions-right subagent-input-actions">
          {pendingCount > 0 && <span className="subagent-input-status" role="status">{labels.subagentPending} ({pendingCount})</span>}
          <button className="send-btn" type="button" aria-label={labels.subagentSend} title={labels.subagentSend}
            disabled={blocked !== null} onClick={send}>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <line x1="12" y1="19" x2="12" y2="5" />
              <polyline points="5 12 12 5 19 12" />
            </svg>
          </button>
        </div>
      </div>
    </footer>
  );
}
