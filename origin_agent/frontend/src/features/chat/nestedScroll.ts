const NESTED_SCROLL_SELECTOR = [
  ".tool-call-detail",
  ".message-content-collapsed",
  ".reasoning-content",
  ".context-extension-content",
  ".tool-embedded-messages-list",
  ".tool-embedded-message",
].join(", ");

// 与既有聊天滚动判断一致，底部允许 1px 的布局舍入误差。
const SCROLL_EDGE_TOLERANCE_PX = 1;

function* nestedScrollables(target: EventTarget | null, boundary: HTMLElement): Generator<HTMLElement> {
  if (!(target instanceof Element) || !boundary.contains(target)) return;
  for (let current: Element | null = target; current && current !== boundary; current = current.parentElement) {
    if (current instanceof HTMLElement && current.matches(NESTED_SCROLL_SELECTOR)
      && current.clientHeight > 0 && current.scrollHeight > current.clientHeight) {
      yield current;
    }
  }
}

export function findNestedScrollConsumer(
  target: EventTarget | null,
  boundary: HTMLElement,
  deltaY: number,
): HTMLElement | null {
  if (!Number.isFinite(deltaY) || deltaY === 0) return null;
  for (const current of nestedScrollables(target, boundary)) {
    const canConsume = deltaY < 0
      ? current.scrollTop > 0
      : current.scrollTop + current.clientHeight < current.scrollHeight - SCROLL_EDGE_TOLERANCE_PX;
    if (canConsume) return current;
  }
  return null;
}

export function hasNestedScrollable(target: EventTarget | null, boundary: HTMLElement): boolean {
  return !nestedScrollables(target, boundary).next().done;
}
