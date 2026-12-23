import { Fragment, type ReactNode } from "react";
import type { ChatMessage, ReplyDisplayPart } from "../types";

interface Props {
  message: ChatMessage;
  streaming?: boolean;
  children: (body: ChatMessage, primary: boolean, streaming?: boolean) => ReactNode;
}

interface SummaryEntry {
  index: number;
  partIndex: number;
  text: string;
}

interface ReplyGroup {
  startIndex: number;
  content: string;
  reasoning: string;
  summaries: Map<string, SummaryEntry>;
}

function collectSummaryParts(group: ReplyGroup): string[] | undefined {
  const parts = [...group.summaries.values()]
    .sort((left, right) => left.index - right.index || left.partIndex - right.partIndex)
    .map((entry) => entry.text)
    .filter(Boolean);
  return parts.length ? parts : undefined;
}

export function groupReplyDisplayParts(parts: ReplyDisplayPart[]): ReplyGroup[] {
  const groups: ReplyGroup[] = [];
  for (const part of parts) {
    if (!part.text) continue;
    let group = groups[groups.length - 1];
    if (!group || (part.kind !== "answer" && group.content)) {
      group = { startIndex: part.index, content: "", reasoning: "", summaries: new Map() };
      groups.push(group);
    }
    if (part.kind === "answer") group.content += part.text;
    else if (part.kind === "reasoning") group.reasoning += part.text;
    else {
      const key = `${part.index}:${part.part_index ?? ""}`;
      const existing = group.summaries.get(key);
      group.summaries.set(key, {
        index: part.index,
        partIndex: part.part_index ?? 0,
        text: (existing?.text || "") + part.text,
      });
    }
  }
  return groups;
}

export default function AssistantReplyParts({ message, streaming, children }: Props) {
  const parts = message.replyParts;
  if (message.role !== "assistant" || !parts) return <>{children(message, true, streaming)}</>;

  const groups = groupReplyDisplayParts(parts);
  if (!groups.length && streaming && message.activeToolCallKey) {
    return <>{children({ ...message, content: "", reasoningContent: undefined, reasoningSummaryParts: undefined }, false, streaming)}</>;
  }
  return <>{groups.map((group, index) => {
    const primary = index === groups.length - 1;
    const summaryParts = collectSummaryParts(group);
    const body: ChatMessage = {
      ...message,
      id: primary ? message.id : `${message.id}:reply:${group.startIndex}`,
      content: group.content,
      reasoningContent: summaryParts ? undefined : (group.reasoning || undefined),
      reasoningSummaryParts: summaryParts,
      activeToolCallKey: primary ? message.activeToolCallKey : undefined,
      reasoningDuration: primary ? message.reasoningDuration : undefined,
      contentDuration: primary ? message.contentDuration : undefined,
      tokensPerSecond: primary ? message.tokensPerSecond : undefined,
      messageSuffix: primary ? message.messageSuffix : undefined,
      dynamicMessageSuffix: primary ? message.dynamicMessageSuffix : undefined,
    };
    return <Fragment key={`${group.startIndex}:${index}`}>{children(body, primary, streaming && primary)}</Fragment>;
  })}</>;
}
