import type { AgentContextUsage, TokenUsageRecord } from "../../types";

export interface AgentUsageItem {
  characterName: string;
  usage: AgentContextUsage | null;
}

export interface AgentUsageTooltipItem {
  characterName: string;
  promptTokens: number | null;
  maxContextTokens: number | null;
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function counter(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function isTokenUsageRecord(value: unknown): value is TokenUsageRecord {
  if (!record(value) || Object.keys(value).length !== 4
    || value.version !== 2 || !counter(value.revision) || !counter(value.token_usage)
    || !record(value.agents)) return false;
  return Object.entries(value.agents).every(([name, usage]) => name.length > 0 && (
    usage === null || (record(usage) && Object.keys(usage).length === 3
      && counter(usage.prompt_tokens) && counter(usage.max_context_tokens)
      && typeof usage.model === "string" && usage.model.length > 0)
  ));
}

export function getVisibleAgentUsage(
  usage: TokenUsageRecord | null, names: readonly string[],
): AgentUsageItem[] {
  return names.map((characterName) => ({
    characterName,
    usage: usage !== null && Object.prototype.hasOwnProperty.call(usage.agents, characterName)
      ? usage.agents[characterName] : null,
  }));
}

export function getContextUsagePercent(promptTokens: number | null, maxContextTokens: number | null): number | null {
  if (promptTokens === null || maxContextTokens === null || maxContextTokens <= 0) return null;
  return Math.min(100, Math.max(0, promptTokens / maxContextTokens * 100));
}

export function getAgentUsageTooltipItems(items: readonly AgentUsageItem[]): AgentUsageTooltipItem[] {
  return items
    .filter((item): item is AgentUsageItem & { usage: AgentContextUsage } => item.usage !== null)
    .map(({ characterName, usage }) => ({
      characterName,
      promptTokens: usage.prompt_tokens,
      maxContextTokens: usage.max_context_tokens,
    }))
    .sort((left, right) => {
      const leftPercent = getContextUsagePercent(left.promptTokens, left.maxContextTokens);
      const rightPercent = getContextUsagePercent(right.promptTokens, right.maxContextTokens);
      if (leftPercent === null) return rightPercent === null ? 0 : 1;
      if (rightPercent === null) return -1;
      return rightPercent - leftPercent;
    });
}

export function decodeAgentUsageTooltip(raw: string | null): AgentUsageTooltipItem[] | null {
  if (raw === null) return null;
  let value: unknown;
  try { value = JSON.parse(raw); } catch { return null; }
  if (!Array.isArray(value)) return null;
  const items: AgentUsageTooltipItem[] = [];
  for (const item of value) {
    if (!record(item) || Object.keys(item).length !== 3
      || typeof item.characterName !== "string" || item.characterName.length === 0) return null;
    const promptTokens = item.promptTokens;
    const maxContextTokens = item.maxContextTokens;
    if (!(promptTokens === null || counter(promptTokens))
      || !(maxContextTokens === null || counter(maxContextTokens))
      || (promptTokens === null) !== (maxContextTokens === null)) return null;
    items.push({ characterName: item.characterName,
      promptTokens, maxContextTokens });
  }
  return items;
}
