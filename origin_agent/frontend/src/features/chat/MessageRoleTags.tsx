import { createContext, useContext } from "react";
import { ALL_INPUT_CHARACTERS, NONE_INPUT_CHARACTERS } from "../../constants/inputTargets";
import type { ChatMessage } from "../../types";
import labels from "./messageRoleLabels.json";

// 仅单一已加载角色的主会话提供已确认主角色；多角色路由的定向可见性不属于异常。
export const SingleChatPrimaryContext = createContext<string | null>(null);

function formatNames(names: readonly string[]): string | null {
  if (names.includes(ALL_INPUT_CHARACTERS)) return labels.all;
  const filtered = names.filter((name) => name !== "" && name !== NONE_INPUT_CHARACTERS);
  return filtered.length ? filtered.join(labels.separator) : null;
}

export default function MessageRoleTags({ message }: { message: ChatMessage }) {
  const primary = useContext(SingleChatPrimaryContext);
  const audience = message.visibleCharacters;
  const visible = audience === undefined ? null : formatNames(audience) ?? labels.noneAudience;
  if (!visible) return null;

  const isUser = message.role === "user";
  const hidden = isUser && primary !== null && audience != null && audience.length > 0 && message.characterName !== primary
    && !audience.includes(ALL_INPUT_CHARACTERS) && !audience.includes(primary);
  const details = [
    labels.visible + visible,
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
      <span className="message-meta-tag">{labels.visible}{visible}</span>
      {hidden && <span className="message-meta-tag message-meta-tag-hidden">{primary}{labels.hidden}</span>}
    </span>
  );
}
