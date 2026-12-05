import type { ChatRuntimeState } from "./chatRuntimeStore";
import labels from "./toolCallRequirementLabels.json";

export const TOOL_CALL_REQUIREMENT_LABELS = labels;

export function isMainSessionBusyForToolCall(
  state: Pick<ChatRuntimeState, "processing" | "mainSessionActivity">,
): boolean {
  return state.processing || state.mainSessionActivity !== null;
}

export function shouldRequireToolCall(
  state: Pick<ChatRuntimeState, "requireToolCall" | "processing" | "mainSessionActivity">,
): boolean {
  return state.requireToolCall && !isMainSessionBusyForToolCall(state);
}
