import { useState, type ReactElement } from "react";
import type { ChatMessage } from "../../types";
import type { PendingChatMessage } from "../chat/types";
import { selectInputDeliveryNotices, useChatRuntimeStore } from "../chat/chatRuntimeStore";
import MessageBody from "../../components/MessageBody";
import MessageAttachments from "../../components/MessageAttachments";
import labels from "./inputTargetMessages.json";

interface InputDeliveryNoticesProps { targetId: string; onImageClick: (src: string) => void }
function DeliveryNotice({ id, item, onImageClick }: Pick<InputDeliveryNoticesProps, "onImageClick"> & {
  id: string; item: PendingChatMessage;
}): ReactElement {
  const [expanded, setExpanded] = useState(false);
  const dismiss = useChatRuntimeStore((state) => state.dismissPendingDelivery);
  const rejected = item.targetSessions.some((target) => item.targetOutcomes[target].status === "rejected");
  const text = rejected ? labels.failed : item.mainConsumption === "unknown"
    && item.targetOutcomes.main?.status === "accepted" ? labels.consumptionUnknown : labels.unknown;
  const message: ChatMessage = { id: `delivery:${id}`, role: "user", content: item.content ?? item.contentPreview };
  return <section className="input-delivery-notice" aria-live="polite">
    <div className="input-delivery-notice-heading"><span>{text}</span>
      <button type="button" aria-label={labels.dismiss} onClick={() => dismiss(id)}>×</button>
    </div>
    <ul>{item.targetSessions.map((target) => <li key={target}>
      {target}: {item.targetOutcomes[target].status}{item.targetOutcomes[target].reason ? ` · ${item.targetOutcomes[target].reason}` : ""}
    </li>)}</ul>
    {item.materialTruncated && <p>{labels.truncated}</p>}
    <details className="ui-disclosure" onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>{labels.details}</summary>
      {expanded && <div className="input-delivery-material">
        <MessageBody message={message} onImageClick={onImageClick} />
        <MessageAttachments message={message} onImageClick={onImageClick} />
      </div>}
    </details>
  </section>;
}
export default function InputDeliveryNotices({ targetId, onImageClick }: InputDeliveryNoticesProps): ReactElement | null {
  const pendingMessages = useChatRuntimeStore((state) => state.pendingMessages);
  const notices = selectInputDeliveryNotices({ pendingMessages }, targetId);
  if (!notices.length) return null;
  return <div className="input-delivery-notices">{notices.map(([id, item]) =>
    <DeliveryNotice key={id} id={id} item={item} onImageClick={onImageClick} />)}</div>;
}
