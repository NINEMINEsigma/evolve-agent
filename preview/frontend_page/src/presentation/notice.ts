let element: HTMLElement | null = null;
let timer: number | null = null;

/** Show a non-blocking project-styled preview notice instead of a native dialog. */
export function showPreviewNotice(message: string): void {
  if (!element || !element.isConnected) {
    element = document.createElement("aside");
    element.className = "preview-notice";
    element.setAttribute("role", "status");
    element.setAttribute("aria-live", "polite");
    document.body.append(element);
  }
  element.textContent = message;
  element.hidden = false;
  if (timer !== null) window.clearTimeout(timer);
  timer = window.setTimeout(() => {
    if (element) element.hidden = true;
    timer = null;
  }, 4200);
}
