import labels from "../components/primitives/mediaPlaybackLabels.json";

export type PendingMediaKind = "audio" | "video";
export const pendingMediaSelector = ".input-inline-audio, .input-inline-video";

export function createPendingMediaChip(kind: PendingMediaKind, id: string, src: string): HTMLSpanElement {
  const chip = document.createElement("span");
  chip.className = `input-inline-${kind}`;
  chip.contentEditable = "false";
  chip.setAttribute(`data-${kind}-id`, id);
  chip.setAttribute(`data-${kind}-src`, src);

  const play = document.createElement("button");
  play.type = "button";
  play.className = "input-inline-preview";
  play.setAttribute("aria-haspopup", "dialog");
  play.setAttribute("aria-label", kind === "audio" ? labels.previewAudio : labels.previewVideo);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "input-inline-remove";
  remove.setAttribute("aria-label", kind === "audio" ? labels.removeAudio : labels.removeVideo);
  chip.append(play, remove);
  return chip;
}

export function readPendingMediaChip(chip: Element) {
  const kind = chip.classList.contains("input-inline-audio") ? "audio" : "video";
  return {
    kind,
    id: chip.getAttribute(`data-${kind}-id`),
    src: chip.getAttribute(`data-${kind}-src`) ?? chip.querySelector(kind)?.getAttribute("src") ?? "",
  } as const;
}

// 旧草稿带有浏览器播放栏；还原草稿时只保留附件标记和新按钮。
export function migratePendingMediaChips(root: ParentNode): void {
  for (const node of root.querySelectorAll(pendingMediaSelector)) {
    if (node.querySelector(".input-inline-preview")) continue;
    const { kind, id, src } = readPendingMediaChip(node);
    if (id && src) node.replaceWith(createPendingMediaChip(kind, id, src));
  }
}
