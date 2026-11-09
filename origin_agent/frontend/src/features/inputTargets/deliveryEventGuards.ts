import type { UserMessageDeliveryEvent } from "../../types";

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
function nonempty(value: unknown): value is string { return typeof value === "string" && value.length > 0; }
export function isUserMessageDeliveryEvent(value: unknown): value is UserMessageDeliveryEvent {
  if (!object(value) || Object.keys(value).some((key) => !["type", "session_id", "client_message_id", "targets"].includes(key))
    || value.type !== "user_message_delivery" || !nonempty(value.session_id) || !nonempty(value.client_message_id)
    || !Array.isArray(value.targets) || !value.targets.length) return false;
  const ids = new Set<string>();
  for (const item of value.targets) {
    if (!object(item) || Object.keys(item).some((key) => !["target_session_id", "status", "reason"].includes(key))
      || !nonempty(item.target_session_id) || ids.has(item.target_session_id)) return false;
    if (item.status === "accepted") {
      if ("reason" in item) return false;
    } else if (item.status !== "rejected" || !nonempty(item.reason)) return false;
    ids.add(item.target_session_id);
  }
  return true;
}
