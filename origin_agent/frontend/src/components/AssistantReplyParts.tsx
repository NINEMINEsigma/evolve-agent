import { Fragment, type ReactNode } from "react";
import type { ChatMessage } from "../types";

interface Props {
  message: ChatMessage;
  streaming?: boolean;
  children: (body: ChatMessage, primary: boolean, streaming?: boolean) => ReactNode;
}

export default function AssistantReplyParts({ message, streaming, children }: Props) {
  const parts = message.replyParts;
  if (message.role !== "assistant" || !parts) return <>{children(message, true, streaming)}</>;

  const summaryIndices = new Set(parts.filter((part) => part.kind === "summary").map((part) => part.index));
  const groups: { index: number; content: string; reasoning: string }[] = [];
  for (const part of parts) {
    if (!part.text || (part.kind === "reasoning" && summaryIndices.has(part.index))) continue;
    let group = groups[groups.length - 1];
    if (!group || (part.kind !== "answer" && group.content)) {
      group = { index: part.index, content: "", reasoning: "" };
      groups.push(group);
    }
    if (part.kind === "answer") group.content += part.text;
    else group.reasoning += part.text;
  }
  if (!groups.length && streaming && message.activeToolCallKey) {
    return <>{children({ ...message, content: "", reasoningContent: undefined }, false, streaming)}</>;
  }
  return <>{groups.map((group, index) => {
    const primary = index === groups.length - 1;
    const body: ChatMessage = {
      ...message,
      id: primary ? message.id : `${message.id}:reply:${group.index}`,
      content: group.content,
      reasoningContent: group.reasoning || undefined,
      activeToolCallKey: primary ? message.activeToolCallKey : undefined,
      reasoningDuration: primary ? message.reasoningDuration : undefined,
      contentDuration: primary ? message.contentDuration : undefined,
      tokensPerSecond: primary ? message.tokensPerSecond : undefined,
      messageSuffix: primary ? message.messageSuffix : undefined,
      dynamicMessageSuffix: primary ? message.dynamicMessageSuffix : undefined,
    };
    return <Fragment key={group.index}>{children(body, primary, streaming && primary)}</Fragment>;
  })}</>;
}
