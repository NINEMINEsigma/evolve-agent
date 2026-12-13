import { useEffect } from "react";
import { DIMENSIONS } from "../constants/dimensions";
import { TIMING } from "../constants/timing";
import usageLabels from "../features/usage/zh-CN.json";
import { decodeAgentUsageTooltip, getContextUsagePercent } from "../features/usage/usageSnapshot";

const CONTEXT_TOOLTIP_VARIANT = "context-usage";
const ROLE_TOOLTIP_VARIANT = "message-roles";
const FOCUSABLE_TOOLTIP_SELECTOR = `[data-tooltip-variant="${CONTEXT_TOOLTIP_VARIANT}"], [data-tooltip-variant="${ROLE_TOOLTIP_VARIANT}"]`;

function readTooltipNumber(host: HTMLElement, attribute: string): number | null {
  const value = host.getAttribute(attribute);
  if (value === null || value.trim() === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function formatTooltipNumber(value: number | null): string {
  return value === null ? usageLabels.unknown : value.toLocaleString();
}

function createText(tagName: string, className: string, text: string): HTMLElement {
  const element = document.createElement(tagName);
  element.className = className;
  element.textContent = text;
  return element;
}

function createContextProgress(percent: number | null): HTMLDivElement {
  const progress = document.createElement("div");
  progress.className = "global-tooltip-context-progress";
  if (percent === null) progress.classList.add("global-tooltip-context-progress--unknown");
  const value = document.createElement("div");
  const tone = percent !== null && percent >= 90 ? "danger" : percent !== null && percent >= 75 ? "warning" : "normal";
  value.className = `global-tooltip-context-progress-value global-tooltip-context-progress-value--${tone}`;
  value.style.width = `${percent ?? 0}%`;
  progress.appendChild(value);
  return progress;
}

function renderContextUsageTooltip(tooltip: HTMLDivElement, host: HTMLElement): boolean {
  const content = document.createElement("div");
  content.className = "global-tooltip-context-usage";
  tooltip.appendChild(content);
  tooltip.classList.add("global-tooltip--context-usage");
  let progressRegion: HTMLElement | null = null;
  const rawItems = host.getAttribute("data-tooltip-agent-usage");
  if (rawItems !== null) {
    const items = decodeAgentUsageTooltip(rawItems);
    const list = document.createElement("div");
    list.className = "global-tooltip-context-agents";
    list.dataset.contextUsageList = "true";
    list.tabIndex = 0;
    list.setAttribute("role", "list");
    list.setAttribute("aria-label", usageLabels.listLabel);
    if (items === null || items.length === 0) {
      if (items === null) console.error("Invalid context usage tooltip data");
      list.appendChild(createText("span", "global-tooltip-context-stat-label", usageLabels.noMeasurement));
    }
    for (const item of items ?? []) {
      const row = document.createElement("div");
      row.className = "global-tooltip-context-agent";
      row.setAttribute("role", "listitem");
      const name = createText("span", "global-tooltip-context-agent-name", item.characterName);
      name.title = item.characterName;
      const percent = getContextUsagePercent(item.promptTokens, item.maxContextTokens);
      const progress = createContextProgress(percent);
      progress.setAttribute("role", "progressbar");
      progress.setAttribute("aria-label", item.characterName);
      progress.setAttribute("aria-valuemin", "0");
      progress.setAttribute("aria-valuemax", "100");
      progress.setAttribute("aria-valuetext", percent === null ? usageLabels.noMeasurement : `${Math.round(percent)}%`);
      if (percent !== null) progress.setAttribute("aria-valuenow", String(percent));
      row.append(name, progress);
      list.appendChild(row);
    }
    progressRegion = list;
  }

  const contextTokens = readTooltipNumber(host, "data-tooltip-context-tokens");
  const maxContextTokens = readTooltipNumber(host, "data-tooltip-max-context-tokens");
  const tokenUsage = readTooltipNumber(host, "data-tooltip-token-usage");
  const percent = getContextUsagePercent(contextTokens, maxContextTokens);
  const remainingTokens = contextTokens !== null && maxContextTokens !== null && maxContextTokens > 0
    ? maxContextTokens - contextTokens : null;
  const usageTone = percent !== null && percent >= 90 ? "danger" : percent !== null && percent >= 75 ? "warning" : "normal";

  const heading = document.createElement("div");
  heading.className = "global-tooltip-context-heading";
  heading.append(
    createText("span", "global-tooltip-context-title", usageLabels.title),
    createText("span", `global-tooltip-context-percent global-tooltip-context-percent--${usageTone}`,
      percent === null ? usageLabels.unknown : `${Math.round(percent)}%`),
  );

  const progress = progressRegion ?? createContextProgress(percent);

  const stats = document.createElement("div");
  stats.className = "global-tooltip-context-stats";
  const usedRow = document.createElement("div");
  usedRow.className = "global-tooltip-context-stat";
  usedRow.append(
    createText("span", "global-tooltip-context-stat-label", usageLabels.recentRequest),
    createText("strong", "global-tooltip-context-stat-value", formatTooltipNumber(contextTokens)),
    createText("span", "global-tooltip-context-stat-detail", `/ ${formatTooltipNumber(maxContextTokens !== null && maxContextTokens > 0 ? maxContextTokens : null)}`),
  );
  const remainingRow = document.createElement("div");
  remainingRow.className = "global-tooltip-context-stat";
  remainingRow.append(
    createText("span", "global-tooltip-context-stat-label", usageLabels.remaining),
    createText(
      "strong",
      `global-tooltip-context-stat-value global-tooltip-context-stat-value--${remainingTokens !== null && remainingTokens < 0 ? "danger" : "normal"}`,
      remainingTokens === null || remainingTokens >= 0 ? formatTooltipNumber(remainingTokens)
        : `${usageLabels.exceeded} ${formatTooltipNumber(Math.abs(remainingTokens))}`,
    ),
  );
  const totalRow = document.createElement("div");
  totalRow.className = "global-tooltip-context-stat global-tooltip-context-stat--total";
  totalRow.append(
    createText("span", "global-tooltip-context-stat-label", usageLabels.sessionTotal),
    createText("strong", "global-tooltip-context-stat-value", formatTooltipNumber(tokenUsage)),
  );
  stats.append(usedRow, remainingRow, totalRow);
  content.append(heading, progress, stats);
  return true;
}

export function useGlobalTooltip() {
  useEffect(() => {
    const tooltip = document.createElement("div");
    tooltip.className = "global-tooltip";
    tooltip.style.setProperty("--tooltip-viewport-margin", `${DIMENSIONS.TOOLTIP_VIEWPORT_MARGIN}px`);
    const arrow = document.createElement("div");
    arrow.className = "global-tooltip-arrow";
    tooltip.appendChild(arrow);
    document.body.appendChild(tooltip);

    let hideTimer: ReturnType<typeof setTimeout> | null = null;
    let activeHost: HTMLElement | null = null;
    let dismissedHost: HTMLElement | null = null;
    const isRoleHost = (host: HTMLElement | null) => host?.dataset.tooltipVariant === ROLE_TOOLTIP_VARIANT;
    const hostObserver = new MutationObserver((records) => {
      if (!activeHost) return;
      if (!activeHost.isConnected) {
        closeTooltip();
      } else if (records.some((record) => record.type === "attributes" && record.target === activeHost)) {
        const text = activeHost.dataset.tooltip;
        if (text) showTooltip(activeHost, text);
        else closeTooltip();
      }
    });
    const isContextHost = (host: HTMLElement | null) => host?.getAttribute("data-tooltip-variant") === CONTEXT_TOOLTIP_VARIANT;
    const clearHideTimer = () => {
      if (hideTimer !== null) clearTimeout(hideTimer);
      hideTimer = null;
    };
    const closeTooltip = () => {
      clearHideTimer();
      hostObserver.disconnect();
      activeHost = null;
      tooltip.classList.remove("visible", "global-tooltip--context-usage");
      tooltip.replaceChildren(arrow);
    };
    const withinContext = (target: EventTarget | null) => target instanceof Node
      && (tooltip.contains(target) || activeHost?.contains(target) === true);

    const showTooltip = (target: HTMLElement, text: string) => {
      if (dismissedHost === target) return;
      clearHideTimer();
      if (isContextHost(target) && activeHost === target && tooltip.classList.contains("visible")) return;
      hostObserver.disconnect();
      activeHost = target;
      dismissedHost = null;
      tooltip.classList.remove("global-tooltip--context-usage");
      tooltip.textContent = "";
      const renderedContextUsage = target.getAttribute("data-tooltip-variant") === CONTEXT_TOOLTIP_VARIANT
        && renderContextUsageTooltip(tooltip, target);
      if (!renderedContextUsage) tooltip.textContent = text;
      tooltip.appendChild(arrow);
      // 在中性坐标按最终宽度布局，避免继承上一次靠边位置的可用空间。
      tooltip.style.top = "0px";
      tooltip.style.left = "0px";
      tooltip.style.right = "";
      tooltip.style.bottom = "";
      tooltip.style.maxWidth = "";

      const rect = target.getBoundingClientRect();
      // offset 尺寸不包含显隐动画的 transform，且已包含最终换行后的高度。
      const tipWidth = tooltip.offsetWidth;
      const tipHeight = tooltip.offsetHeight;
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const margin = DIMENSIONS.TOOLTIP_VIEWPORT_MARGIN;
      const gap = DIMENSIONS.TOOLTIP_ANCHOR_GAP;
      const anchorCenter = rect.left + rect.width / 2;
      const spaceBelow = vh - margin - rect.bottom - gap;
      const spaceAbove = rect.top - gap - margin;
      const placeAbove = tipHeight > spaceBelow && spaceAbove > spaceBelow;
      const preferredTop = placeAbove ? rect.top - tipHeight - gap : rect.bottom + gap;
      const top = Math.max(margin, Math.min(preferredTop, vh - margin - tipHeight));
      const left = Math.max(margin, Math.min(anchorCenter - tipWidth / 2, vw - margin - tipWidth));

      tooltip.style.top = `${top}px`;
      tooltip.style.left = `${left}px`;

      const arrowInset = Math.min(DIMENSIONS.TOOLTIP_ARROW_EDGE_INSET, tipWidth / 2);
      const arrowCenter = Math.max(arrowInset, Math.min(anchorCenter - left, tipWidth - arrowInset));
      arrow.className = `global-tooltip-arrow ${placeAbove ? "bottom" : "top"}`;
      arrow.style.top = "";
      arrow.style.bottom = "";
      arrow.style.right = "";
      // 仅在此补偿一次箭头半宽，并将主体边框坐标换算到绝对定位包含块。
      arrow.style.left = `${arrowCenter - tooltip.clientLeft - arrow.offsetWidth / 2}px`;
      tooltip.classList.add("visible");
      if (isContextHost(target) || isRoleHost(target)) {
        hostObserver.observe(document.body, { childList: true, subtree: true });
        if (isRoleHost(target)) hostObserver.observe(target, { attributeFilter: ["data-tooltip"] });
      }
    };

    const hideTooltip = () => {
      clearHideTimer();
      hideTimer = setTimeout(() => {
        hideTimer = null;
        if (isContextHost(activeHost) && withinContext(document.activeElement)) return;
        closeTooltip();
      }, isContextHost(activeHost) ? TIMING.CONTEXT_TOOLTIP_HIDE_DELAY : TIMING.TOOLTIP_HIDE_DELAY);
    };

    const onMouseEnter = (e: MouseEvent) => {
      const target = e.target;
      if (!(target instanceof Element)) return;
      const host = target.closest<HTMLElement>("[data-tooltip]");
      if (!host) return;
      const tooltipText = host.getAttribute("data-tooltip");
      if (!tooltipText) return;
      showTooltip(host, tooltipText);
    };

    const onMouseLeave = (e: MouseEvent) => {
      const target = e.target;
      const related = e.relatedTarget;
      if (dismissedHost && target instanceof Node && dismissedHost.contains(target)
        && !(related instanceof Node && dismissedHost.contains(related))) dismissedHost = null;
      if (isContextHost(activeHost) && withinContext(related)) return;
      if (!(target instanceof Element) || !(related instanceof Node)) {
        hideTooltip();
        return;
      }
      // 从触发源向上查找最近的 tooltip 宿主元素（带 data-tooltip）
      const host = target.closest("[data-tooltip]");
      if (host && (host === related || host.contains(related))) {
        // 鼠标仍在宿主元素范围内（只是从子元素移到另一个子元素），不隐藏
        return;
      }
      hideTooltip();
    };

    const onTooltipEnter = () => {
      if (isContextHost(activeHost)) clearHideTimer();
    };
    const onTooltipLeave = (event: MouseEvent) => {
      if (isContextHost(activeHost) && !withinContext(event.relatedTarget)) hideTooltip();
    };
    const onFocusIn = (event: FocusEvent) => {
      if (isContextHost(activeHost) && withinContext(event.target)) clearHideTimer();
      if (!(event.target instanceof Element)) return;
      const host = event.target.closest<HTMLElement>(FOCUSABLE_TOOLTIP_SELECTOR);
      const text = host?.getAttribute("data-tooltip");
      if (host && text) showTooltip(host, text);
    };
    const onFocusOut = (event: FocusEvent) => {
      if (dismissedHost && event.target instanceof Node && dismissedHost.contains(event.target)
        && !(event.relatedTarget instanceof Node && dismissedHost.contains(event.relatedTarget))) dismissedHost = null;
      if (activeHost?.matches(FOCUSABLE_TOOLTIP_SELECTOR) && !withinContext(event.relatedTarget)) hideTooltip();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (!activeHost?.matches(FOCUSABLE_TOOLTIP_SELECTOR) || event.defaultPrevented) return;
      if (event.key === "Escape") {
        const host = activeHost;
        const returnFocus = tooltip.contains(document.activeElement);
        const ownsFocus = withinContext(document.activeElement);
        dismissedHost = host;
        closeTooltip();
        if (ownsFocus) event.preventDefault();
        if (returnFocus && host.isConnected) host.focus();
      } else if (event.key === "ArrowDown" && event.target instanceof Node && activeHost.contains(event.target)) {
        const list = tooltip.querySelector<HTMLElement>("[data-context-usage-list]");
        if (list) {
          event.preventDefault();
          list.focus();
        }
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      if (!(event.target instanceof Element)) return;
      const host = event.target.closest<HTMLElement>(FOCUSABLE_TOOLTIP_SELECTOR);
      if (host && event.pointerType === "touch") {
        dismissedHost = null;
        const text = host.getAttribute("data-tooltip");
        if (text) showTooltip(host, text);
      } else if (activeHost?.matches(FOCUSABLE_TOOLTIP_SELECTOR) && !withinContext(event.target)) {
        dismissedHost = null;
        closeTooltip();
      }
    };

    // Native capture listeners on the whole document so data-tooltip also works
    // inside createPortal content rendered to document.body (e.g. MediaDetailsWindow).
    document.addEventListener("mouseenter", onMouseEnter, true);
    document.addEventListener("mouseleave", onMouseLeave, true);
    tooltip.addEventListener("mouseenter", onTooltipEnter);
    tooltip.addEventListener("mouseleave", onTooltipLeave);
    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("focusout", onFocusOut);
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);

    return () => {
      document.removeEventListener("mouseenter", onMouseEnter, true);
      document.removeEventListener("mouseleave", onMouseLeave, true);
      tooltip.removeEventListener("mouseenter", onTooltipEnter);
      tooltip.removeEventListener("mouseleave", onTooltipLeave);
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("focusout", onFocusOut);
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
      closeTooltip();
      dismissedHost = null;
      tooltip.remove();
    };
  }, []);
}
