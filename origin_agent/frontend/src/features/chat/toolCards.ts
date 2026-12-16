import type { ChatMessage, MessageContent, ToolCardData, ToolCardResult, ToolCardStatus } from "../../types";
import type { HistoryToolCardDto } from "./types";
import labels from "./toolCardLabels.json";

export function toolCardLiveId(toolCallId: string): string {
  return `tool-card:${toolCallId}`;
}

export function historyToolCardToChatMessage(
  rowId: string,
  historyIndex: number,
  characterName: string | null | undefined,
  card: HistoryToolCardDto,
): ChatMessage {
  const resultContent = card.result_content ?? null;
  const result = resultContent === null && card.result_history_index == null
    ? undefined
    : makeToolCardResult(resultContent, {
        content: resultContent ?? "",
        toolCallMeta: card.tool_call_meta ?? undefined,
        embeddedMessages: card.embedded_messages ?? undefined,
        isError: card.is_error,
        historyIndex: card.result_history_index ?? undefined,
      });
  const data: ToolCardData = {
    request: {
      toolCallId: card.tool_call_id,
      toolName: card.tool_name,
      args: card.request_args,
      argsRaw: card.request_args_raw ?? undefined,
    },
    status: card.status,
    result,
  };
  return {
    id: rowId,
    role: "tool",
    content: `${characterName ? `${characterName} ` : ""}⚡ ${card.tool_name}`,
    messageIndex: historyIndex,
    characterName: characterName ?? undefined,
    toolName: card.tool_name,
    toolArgs: card.request_args,
    toolCard: data,
    toolCallMeta: result?.toolCallMeta,
    isError: result?.isError,
  };
}

export function mergeToolCardStatus(
  current: ToolCardStatus | undefined,
  incoming: ToolCardStatus,
): ToolCardStatus {
  if (!current) return incoming;
  if ((current === "succeeded" || current === "failed")
    && (incoming === "running" || incoming === "missing_result")) return current;
  if (current === "running" && incoming === "missing_result") return current;
  return incoming;
}

export function preferKnownHistoryToolResult(previous: ChatMessage | undefined, incoming: ChatMessage): ChatMessage {
  const known = previous?.toolCard;
  const next = incoming.toolCard;
  if (!previous || !known?.result || !next || next.result
    || known.request.toolCallId !== next.request.toolCallId
    || mergeToolCardStatus(known.status, next.status) !== known.status) return incoming;
  return { ...incoming, toolCard: { ...next, status: known.status, result: known.result },
    toolCallMeta: previous.toolCallMeta, isError: previous.isError };
}

export function projectLinkedToolCard(history: ChatMessage, live: ChatMessage): ChatMessage {
  const canonical = history.toolCard;
  const realtime = live.toolCard;
  if (!canonical || !realtime || canonical.request.toolCallId !== realtime.request.toolCallId
    || canonical.result) return history;
  const status = mergeToolCardStatus(realtime.status, canonical.status);
  return {
    ...history,
    toolCard: { ...canonical, status, result: realtime.result },
    toolCallMeta: realtime.result?.toolCallMeta,
    isError: realtime.result?.isError,
    imageMarkdown: live.imageMarkdown,
    downloadInfo: live.downloadInfo,
  };
}

export function mergeToolCard(
  current: ToolCardData | undefined,
  patch: Partial<ToolCardData> & { request?: Partial<ToolCardData["request"]> },
): ToolCardData {
  const request = {
    ...(current?.request || { toolCallId: patch.request?.toolCallId || "" }),
    ...(patch.request || {}),
  };
  return {
    request,
    status: mergeToolCardStatus(current?.status, patch.status || current?.status || "running"),
    result: patch.result === undefined ? current?.result : patch.result,
  };
}

export function toolCardSummary(card: ToolCardData): string {
  const name = card.request.toolName || "tool";
  return `⚡ ${name} · ${labels.status[card.status]}`;
}

export function toolCardResultSizeLabel(result: ToolCardResult | undefined): string | null {
  const size = result?.size;
  if (!size) return null;
  const characters = labels.resultCharacters.replace("{count}", size.characters.toLocaleString("zh-CN"));
  if (size.mediaBlocks === 0) return characters;
  const media = labels.resultMediaBlocks.replace("{count}", size.mediaBlocks.toLocaleString("zh-CN"));
  return `${media} + ${characters}`;
}

export function hasVisibleAssistantContent(message: ChatMessage): boolean {
  if (message.role !== "assistant") return true;
  const content = typeof message.content === "string"
    ? message.content
    : message.content.some((block) => block.type === "text" ? block.text.trim() : true);
  return Boolean(content || message.reasoningContent?.trim());
}

function countCharacters(text: string): number {
  let count = text.length;
  for (const character of text) {
    if (character.length === 2) count -= 1;
  }
  return count;
}

export function makeToolCardResult(
  rawContent: MessageContent | null,
  result: Omit<ToolCardResult, "size">,
): ToolCardResult {
  if (rawContent === null) return { ...result, size: null };
  if (typeof rawContent === "string") {
    return { ...result, size: { characters: countCharacters(rawContent), mediaBlocks: 0 } };
  }
  let characters = 0;
  let mediaBlocks = 0;
  for (const block of rawContent) {
    if (block.type === "text") characters += countCharacters(block.text);
    else mediaBlocks += 1;
  }
  return { ...result, size: { characters, mediaBlocks } };
}
