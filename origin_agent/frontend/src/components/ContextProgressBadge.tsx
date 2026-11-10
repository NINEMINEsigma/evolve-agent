import type { AgentContextUsage } from "../types";
import labels from "../features/usage/zh-CN.json";
import { getAgentUsageTooltipItems, getContextUsagePercent, type AgentUsageItem } from "../features/usage/usageSnapshot";

export interface ContextProgressBadgeProps {
  characterName: string;
  usage: AgentContextUsage | null;
  tokenUsage: number | null;
  tooltipItems?: readonly AgentUsageItem[];
}

export default function ContextProgressBadge({ characterName, usage, tokenUsage, tooltipItems }: ContextProgressBadgeProps) {
  const percent = getContextUsagePercent(usage?.prompt_tokens ?? null, usage?.max_context_tokens ?? null);
  const reading = percent === null ? labels.unknown : `${Math.round(percent)}%`;

  return (
    <span
      className="context-progress-badge"
      data-tooltip={labels.title}
      data-tooltip-variant="context-usage"
      data-tooltip-character-name={characterName}
      data-tooltip-agent-usage={tooltipItems === undefined ? undefined : JSON.stringify(getAgentUsageTooltipItems(tooltipItems))}
      data-tooltip-context-tokens={usage?.prompt_tokens}
      data-tooltip-max-context-tokens={usage?.max_context_tokens}
      data-tooltip-token-usage={tokenUsage ?? undefined}
      role="img"
      tabIndex={0}
      aria-label={`${labels.title}: ${characterName} ${percent === null ? labels.noMeasurement : reading}`}
    >
      <span className="context-progress-track" aria-hidden="true">
        <span className="context-progress-value" style={{ width: `${percent ?? 0}%` }} />
      </span>
      <span className="context-progress-label">{reading}</span>
    </span>
  );
}
