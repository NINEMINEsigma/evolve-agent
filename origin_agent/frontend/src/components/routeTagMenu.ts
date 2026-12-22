import { ALL_INPUT_CHARACTERS, NONE_INPUT_CHARACTERS } from "../constants/inputTargets";
import labels from "./mentionLabels.json";

export type RouteKind = "visible" | "response";
export type RouteSpecial = "all" | "none";

export interface RouteAgentRow {
  id: string;
  kind: "special" | "agent";
  special?: RouteSpecial;
  name?: string;
  label: string;
  description: string;
  selected: boolean;
}

function matchesQuery(query: string, ...values: string[]): boolean {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return true;
  return values.some((value) => value.toLowerCase().includes(normalized));
}

export function buildRouteAgentRows(
  routeKind: RouteKind,
  query: string,
  agents: readonly string[],
  primaryAgent: string | null,
  special: RouteSpecial | null,
  selectedAgents: readonly string[],
): RouteAgentRow[] {
  const rows: RouteAgentRow[] = [];
  for (const agent of agents) {
    const description = routeKind === "visible"
      ? labels.routeVisibleAgentDescription.replace("{name}", agent)
      : (agent === primaryAgent
        ? labels.routeResponseMainDescription
        : labels.routeResponseAgentDescription).replace("{name}", agent);
    if (!matchesQuery(query, agent, description)) continue;
    rows.push({
      id: `agent:${agent}`, kind: "agent", name: agent, label: agent,
      description, selected: special === null && selectedAgents.includes(agent),
    });
  }
  const allLabel = routeKind === "visible" ? labels.routeVisibleAllLabel : labels.routeResponseAllLabel;
  const allDescription = routeKind === "visible"
    ? labels.routeVisibleAllDescription : labels.routeResponseAllDescription;
  if (matchesQuery(query, allLabel, allDescription)) {
    rows.push({
      id: "special:all", kind: "special", special: "all", label: allLabel,
      description: allDescription, selected: special === "all",
    });
  }
  const noneLabel = routeKind === "visible" ? labels.routeVisibleNoneLabel : labels.routeResponseNoneLabel;
  const noneDescription = routeKind === "visible"
    ? labels.routeVisibleNoneDescription : labels.routeResponseNoneDescription;
  if (matchesQuery(query, noneLabel, noneDescription)) {
    rows.push({
      id: "special:none", kind: "special", special: "none", label: noneLabel,
      description: noneDescription, selected: special === "none",
    });
  }
  return rows;
}

export function buildRouteTag(
  routeKind: RouteKind,
  special: RouteSpecial | null,
  selectedAgents: readonly string[],
  agents: readonly string[],
): string | null {
  if (special === "all") return `@${routeKind}(${ALL_INPUT_CHARACTERS})`;
  if (special === "none") return `@${routeKind}(${NONE_INPUT_CHARACTERS})`;
  const ordered = agents.filter((agent) => selectedAgents.includes(agent));
  if (!ordered.length) return null;
  return `@${routeKind}(${ordered.join(", ")})`;
}

export function routeKindTitle(routeKind: RouteKind): string {
  return routeKind === "visible" ? labels.routeVisibleGroup : labels.routeResponseGroup;
}
