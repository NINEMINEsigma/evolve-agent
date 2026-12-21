import { Fragment, useEffect, useRef } from "react";
import PopupLayer from "./primitives/PopupLayer";
import labels from "./mentionLabels.json";
import type { RouteKind } from "./routeTagMenu";

export interface MentionItem {
  id: string;
  label: string;
  description?: string;
  icon?: "file" | "dir" | "skill" | "route-visible" | "route-response";
  group?: "route" | "file" | "skill";
  kind: "route-kind" | "file" | "dir" | "skill";
  routeKind?: RouteKind;
}

interface MentionMenuProps {
  items: MentionItem[];
  selectedIndex: number;
  onSelect: (item: MentionItem) => void;
  position: { x: number; y: number; openUpward: boolean };
}

const ICON_SVG: Record<string, string> = {
  file: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
  dir: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>',
  skill: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2L2 7l10 5 10-5-10-5z"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
  "route-visible": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="2.5"/></svg>',
  "route-response": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 6 6v5"/></svg>',
};

function groupLabel(group: MentionItem["group"]): string | null {
  if (group === "route") return labels.routeGroup;
  if (group === "file") return labels.fileGroup;
  if (group === "skill") return labels.skillGroup;
  return null;
}

export default function MentionMenu({
  items,
  selectedIndex,
  onSelect,
  position,
}: MentionMenuProps) {
  const listRef = useRef<HTMLDivElement>(null);

  // 滚动选中项到可视区
  useEffect(() => {
    const el = listRef.current?.querySelector<HTMLElement>(
      `[data-idx="${selectedIndex}"]`,
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [selectedIndex]);

  if (items.length === 0) return null;

  let previousGroup: MentionItem["group"];
  return (
    <PopupLayer
      position={{ x: position.x, y: position.y }}
      className="mention-menu"
      style={position.openUpward ? { transform: "translateY(-100%)" } : undefined}
      containerRef={listRef}
    >
      {items.map((item, i) => {
        const heading = item.group !== undefined && item.group !== previousGroup
          ? groupLabel(item.group) : null;
        previousGroup = item.group;
        return (
          <Fragment key={item.id}>
            {heading && <div className="mention-group-label" role="presentation">{heading}</div>}
            <div
              data-idx={i}
              className={`mention-item${i === selectedIndex ? " active" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                onSelect(item);
              }}
            >
              <span
                className="mention-item-icon"
                dangerouslySetInnerHTML={{
                  __html: ICON_SVG[item.icon || "file"] || ICON_SVG.file,
                }}
              />
              <span className="mention-item-text">
                <span className="mention-item-label">{item.label}</span>
                {item.description && (
                  <span className="mention-item-desc">{item.description}</span>
                )}
              </span>
            </div>
          </Fragment>
        );
      })}
    </PopupLayer>
  );
}
