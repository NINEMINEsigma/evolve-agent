import { createContext, useContext } from "react";
import { ALL_INPUT_CHARACTERS } from "../../constants/inputTargets";
import { NO_CHARACTER_SELECTION } from "../../constants/session";
import type { ChatMessage } from "../../types";
import labels from "./messageRoleLabels.json";

// 仅普通主会话提供已确认的主角色；多 Agent 的定向可见性不属于异常。
export const SingleChatPrimaryContext = createContext<string | null>(null);

function formatNames(names: string[]): string {
  if (names.includes(ALL_INPUT_CHARACTERS)) return labels.all;
  return names.filter((name) => name !== NO_CHARACTER_SELECTION).join(labels.separator);
}

export default function MessageRoleTags({ message }: { message: ChatMessage }) {
  const primary = useContext(SingleChatPrimaryContext);
  const audience = message.visibleCharacters;
  const visible = audience?.length ? formatNames(audience) || labels.none : null;
  const response = formatNames(message.responseCharacters ?? []);
  if (!visible && !response) return null;

  const isUser = message.role === "user";
  const hidden = isUser && primary !== null && audience != null && audience.length > 0 && message.characterName !== primary
    && !audience.includes(ALL_INPUT_CHARACTERS) && !audience.includes(primary);
  const details = [
    visible && labels.visible + visible,
    response ? labels.response + response : isUser && labels.response + labels.defaultResponse,
    isUser && primary && labels.current + primary,
    hidden && labels.hiddenHint,
  ].filter(Boolean).join("\n");

  return (
    <span
      className="message-meta-tags"
      data-tooltip={details}
      data-tooltip-variant="message-roles"
      role="group"
      aria-label={details}
      tabIndex={0}
    >
      {visible && <span className="message-meta-tag">{labels.visible}{visible}</span>}
      {response && <span className="message-meta-tag message-meta-tag-response">{labels.response}{response}</span>}
      {hidden && <span className="message-meta-tag message-meta-tag-hidden">{primary}{labels.hidden}</span>}
    </span>
  );
}
