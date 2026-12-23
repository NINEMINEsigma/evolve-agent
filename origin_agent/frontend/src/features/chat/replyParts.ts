import type { ReplyDisplayPart } from "../../types";
import { isJsonObject } from "../../utils/jsonValue";

export function isReplyDisplayPart(value: unknown): value is ReplyDisplayPart {
  if (!isJsonObject(value) || typeof value.index !== "number" || !Number.isInteger(value.index) || value.index < 0) return false;
  if (value.part_index !== undefined && value.part_index !== null
    && (typeof value.part_index !== "number" || !Number.isInteger(value.part_index) || value.part_index < 0)) return false;
  return (value.kind === "answer" || value.kind === "reasoning" || value.kind === "summary") && typeof value.text === "string";
}

export function isReplyDisplayPartList(value: unknown): value is ReplyDisplayPart[] {
  return Array.isArray(value) && value.every(isReplyDisplayPart);
}

export function applyReplyPartUpdates(parts: ReplyDisplayPart[] | undefined, updates: ReplyDisplayPart[]): ReplyDisplayPart[] {
  const keyOf = (part: ReplyDisplayPart) => `${part.index}:${part.kind}:${part.part_index ?? ""}`;
  const byKey = new Map((parts ?? []).map((part) => [keyOf(part), part] as const));
  for (const part of updates) {
    const key = keyOf(part);
    const previous = byKey.get(key);
    byKey.set(key, previous ? { ...part, text: previous.text + part.text } : part);
  }
  return [...byKey.values()].sort((a, b) => a.index - b.index);
}
