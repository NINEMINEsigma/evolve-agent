import type { MessageContent } from "../../types";
import { INPUT_DELIVERY_PREVIEW_LIMIT } from "../../constants/inputTargets";
import labels from "./inputTargetMessages.json";

export function countInputMaterialCharacters(content: MessageContent): number {
  if (typeof content === "string") return content.length;
  return content.reduce((count, block) => {
    switch (block.type) {
      case "text": return count + block.text.length;
      case "image_url": return count + block.image_url.url.length;
      case "input_audio": return count + block.input_audio.data.length + block.input_audio.format.length;
      case "video_url": return count + block.video_url.url.length;
    }
  }, 0);
}
export function previewInputMaterial(content: MessageContent): string {
  if (typeof content === "string") return content.slice(0, INPUT_DELIVERY_PREVIEW_LIMIT);
  let preview = "";
  for (const block of content) {
    if (preview.length >= INPUT_DELIVERY_PREVIEW_LIMIT) break;
    const text = block.type === "text" ? block.text.slice(0, INPUT_DELIVERY_PREVIEW_LIMIT - preview.length)
      : block.type === "image_url" ? labels.image : block.type === "input_audio" ? labels.audio : labels.video;
    preview = `${preview}${preview ? "\n" : ""}${text}`.slice(0, INPUT_DELIVERY_PREVIEW_LIMIT);
  }
  return preview;
}
