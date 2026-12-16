import { useState } from "react";
import type { ChatMessage } from "../types";
import MessageBody from "./MessageBody";
import MessageAttachments from "./MessageAttachments";
import EmbeddedToolMessages from "./EmbeddedToolMessages";
import { toolCardResultSizeLabel, toolCardSummary } from "../features/chat/toolCards";
import { useMessageRenderEnvironment } from "./primitives/MessageRenderEnvironment";

interface ToolCallCardProps {
  message: ChatMessage;
  onImageClick: (src: string) => void;
  onToggleCollapse: (id: string) => void;
  onUserHeightMutation?: () => void;
  /** system 角色用户消息显示开关；由调用方显式传入，避免离线注入运行时 store。 */
  showSystemUserMessages?: boolean;
}

export default function ToolCallCard({
  message,
  onImageClick,
  onToggleCollapse,
  onUserHeightMutation,
  showSystemUserMessages = true,
}: ToolCallCardProps) {
  const environment = useMessageRenderEnvironment();
  const [rawToolJson, setRawToolJson] = useState(false);
  const card = message.toolCard;
  if (!card) return null;
  const summary = toolCardSummary(card);
  const resultSize = toolCardResultSizeLabel(card.result);
  const collapsed = message.collapsed !== false;
  const resultMessage: ChatMessage | null = card.result ? {
    id: `${message.id}:result`,
    role: "tool",
    content: card.result.content,
    toolName: card.request.toolName,
    imageMarkdown: card.result.imageMarkdown,
    downloadInfo: card.result.downloadInfo,
    toolCallMeta: card.result.toolCallMeta,
    isError: card.result.isError,
  } : null;
  const requestMessage: ChatMessage = {
    id: `${message.id}:request`,
    role: "tool",
    content: `${message.characterName ? `${message.characterName} ` : ""}⚡ ${card.request.toolName || "tool"}`,
    toolName: card.request.toolName,
    toolArgs: card.request.args,
  };

  return (
    <div className={`tool-call-card tool-call-card-${card.status}`} data-chat-scope="tool-call">
      <button
        type="button"
        className={`tool-call-summary ${collapsed ? "" : "tool-call-summary-open"}`}
        onClick={() => {
          onUserHeightMutation?.();
          onToggleCollapse(message.id);
        }}
        title={resultSize === null ? summary : `${summary} · ${resultSize}`}
      >
        <span className="tool-call-summary-text">{summary}</span>
        {resultSize !== null && <span className="tool-call-summary-size">{resultSize}</span>}
      </button>
      {!collapsed && (
        <div className="tool-call-detail message-content-collapsed" data-chat-scope="tool-detail">
          <div className="tool-card-toolbar">
            <button
              type="button"
              className="tool-card-view-toggle"
              aria-pressed={rawToolJson}
              title={rawToolJson ? "切换至默认预览" : "切换至原始 JSON"}
              onClick={() => {
                onUserHeightMutation?.();
                setRawToolJson((current) => !current);
              }}
            >
              原始 JSON
            </button>
          </div>
          <section className="tool-card-section tool-card-request">
            <div className="tool-card-section-title">请求参数</div>
            {card.request.argsRaw && (!card.request.args || Object.keys(card.request.args).length === 0) ? (
              <pre className="tool-args-raw-content">{card.request.argsRaw}</pre>
            ) : (
              <MessageBody message={requestMessage} rawToolJson={rawToolJson} onImageClick={onImageClick} onUserHeightMutation={onUserHeightMutation} />
            )}
          </section>
          <section className="tool-card-section tool-card-result">
            <div className="tool-card-section-title">工具结果</div>
            {resultMessage && card.result ? (
              <>
                <MessageBody message={resultMessage} rawToolJson={rawToolJson} onImageClick={onImageClick} onUserHeightMutation={onUserHeightMutation} />
                <MessageAttachments message={resultMessage} onImageClick={onImageClick} resolveResource={environment.resolveResource} />
                {card.result.toolCallMeta && (
                  <div className="tool-call-meta">
                    申请 {card.result.toolCallMeta.application_time}
                    {card.result.toolCallMeta.approval_duration_ms > 0 && ` | 审批 ${card.result.toolCallMeta.approval_duration_ms}ms`}
                    {card.result.toolCallMeta.invocation_duration_ms !== undefined && ` | 调用 ${card.result.toolCallMeta.invocation_duration_ms}ms`}
                  </div>
                )}
              </>
            ) : (
              <div className="tool-card-result-placeholder">
                {card.status === "missing_result" ? "未返回结果" : "工具执行中…"}
              </div>
            )}
          </section>
        </div>
      )}
      {card.result?.embeddedMessages && (
        <EmbeddedToolMessages
          messages={card.result.embeddedMessages}
          onImageClick={onImageClick}
          onUserHeightMutation={onUserHeightMutation}
          showSystemUserMessages={showSystemUserMessages}
        />
      )}
    </div>
  );
}
