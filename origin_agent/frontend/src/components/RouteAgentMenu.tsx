import { useEffect, useRef } from "react";
import PopupLayer from "./primitives/PopupLayer";
import labels from "./mentionLabels.json";
import {
  buildRouteAgentRows, buildRouteTag, routeKindTitle,
  type RouteAgentRow, type RouteKind, type RouteSpecial,
} from "./routeTagMenu";

interface RouteAgentMenuProps {
  routeKind: RouteKind;
  query: string;
  agents: readonly string[];
  primaryAgent: string | null;
  special: RouteSpecial | null;
  selectedAgents: readonly string[];
  selectedIndex: number;
  position: { x: number; y: number; openUpward: boolean };
  onToggleRow: (row: RouteAgentRow) => void;
  onConfirm: () => void;
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="3" aria-hidden="true">
      <polyline points="5 12 10 17 19 7" />
    </svg>
  );
}

export default function RouteAgentMenu({
  routeKind,
  query,
  agents,
  primaryAgent,
  special,
  selectedAgents,
  selectedIndex,
  position,
  onToggleRow,
  onConfirm,
}: RouteAgentMenuProps) {
  const listRef = useRef<HTMLDivElement>(null);
  const rows = buildRouteAgentRows(routeKind, query, agents, primaryAgent, special, selectedAgents);
  const tag = buildRouteTag(routeKind, special, selectedAgents, agents);

  useEffect(() => {
    const el = listRef.current?.querySelector<HTMLElement>(`[data-idx="${selectedIndex}"]`);
    el?.scrollIntoView({ block: "nearest" });
  }, [selectedIndex, query]);

  return (
    <PopupLayer
      position={{ x: position.x, y: position.y }}
      className={`mention-menu route-agent-menu route-agent-menu-${routeKind}`}
      style={position.openUpward ? { transform: "translateY(-100%)" } : undefined}
    >
      <div className="mention-group-label route-agent-title" role="presentation">
        {routeKindTitle(routeKind)}
      </div>
      <div
        ref={listRef}
        className="route-agent-list"
        role="listbox"
        aria-multiselectable="true"
        aria-label={routeKindTitle(routeKind)}
      >
        {rows.map((row, index) => (
          <div
            key={row.id}
            data-idx={index}
            role="option"
            aria-selected={row.selected}
            className={`mention-item route-agent-item${index === selectedIndex ? " active" : ""}${row.selected ? " selected" : ""}`}
            onMouseDown={(event) => {
              event.preventDefault();
              onToggleRow(row);
            }}
          >
            <span className={`route-agent-check${row.selected ? " checked" : ""}`} aria-hidden="true">
              {row.selected && <CheckIcon />}
            </span>
            <span className="mention-item-text">
              <span className="mention-item-label">{row.label}</span>
              <span className="mention-item-desc">{row.description}</span>
            </span>
          </div>
        ))}
        {rows.length === 0 && (
          <div className="route-agent-empty">{labels.routeAgentEmpty}</div>
        )}
      </div>
      <div className="route-agent-footer">
        <div className="route-agent-preview">{tag ?? labels.routeAgentNeedSelection}</div>
        <div className="route-agent-footer-row">
          <span className="route-agent-hint">{labels.routeAgentShortcuts}</span>
          <button
            type="button"
            className="route-agent-confirm"
            disabled={!tag}
            onMouseDown={(event) => {
              event.preventDefault();
              if (tag) onConfirm();
            }}
          >
            {labels.routeAgentInsert}
          </button>
        </div>
      </div>
    </PopupLayer>
  );
}
