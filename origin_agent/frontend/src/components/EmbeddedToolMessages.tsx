import { useId } from "react";
import type { ChatMessage, EmbeddedToolMessage } from "../types";
import MessageBody from "./MessageBody";
import { isMessageVisible } from "../features/chat/messageVisibility";
import labels from "../features/chat/embeddedToolMessages.json";

interface EmbeddedToolMessagesProps {
  messages: EmbeddedToolMessage[];
  onImageClick: (src: string) => void;
  onUserHeightMutation?: () => void;
  /** system 角色用户消息显示开关；由调用方显式传入，避免离线注入运行时 store。 */
  showSystemUserMessages?: boolean;
}

export default function EmbeddedToolMessages({
  messages,
  onImageClick,
  onUserHeightMutation,
  showSystemUserMessages = true,
}: EmbeddedToolMessagesProps) {
  const localPrefix = useId();
  const titleId = `${localPrefix}:title`;
  const visibleMessages = messages
    .map((message, index) => ({ message, index }))
    .filter(({ message }) => isMessageVisible(message.role, message.character_name, showSystemUserMessages));
  if (visibleMessages.length === 0) return null;
  return (
    <div className="tool-embedded-messages" data-chat-scope="embedded-messages" role="group" aria-labelledby={titleId}>
      <div className="tool-embedded-messages-title" id={titleId}>{labels.title}</div>
      <div
        className="tool-embedded-messages-list"
        id={`${localPrefix}:list`}
        role="region"
        tabIndex={0}
        aria-label={labels.groupLabel}
      >
        {visibleMessages.map(({ message: embedded, index }) => {
          const message: ChatMessage = {
            id: `${localPrefix}:embedded:${index}`,
            role: "user",
            content: embedded.content,
            characterName: embedded.character_name,
          };
          const sender = embedded.character_name || labels.fallbackSender;
          return (
            <article
              className="tool-embedded-message"
              key={message.id}
              id={message.id}
              tabIndex={0}
              aria-label={labels.messageLabel.replace("{name}", sender)}
              data-chat-scope="embedded-message"
              data-message-role="user"
              data-character-name={embedded.character_name}
            >
              <div className="tool-embedded-message-meta">
                {sender}
                {embedded.source ? ` · ${embedded.source}` : ""}
                {embedded.timestamp ? ` · ${embedded.timestamp}` : ""}
              </div>
              <MessageBody
                message={message}
                onImageClick={onImageClick}
                onUserHeightMutation={onUserHeightMutation}
              />
            </article>
          );
        })}
      </div>
    </div>
  );
}
