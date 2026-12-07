import labels from "./chatWaitingBubble.json";

export default function ChatWaitingBubble() {
  return (
    <div className="message message-assistant message-new" data-chat-scope="waiting" data-message-role="assistant"
      role="status" aria-label={labels.waiting}>
      <div className="message-avatar waiting-avatar" aria-hidden="true">⚡</div>
      <div className="message-bubble" data-chat-scope="bubble" aria-hidden="true">
        <div className="typing-indicator"><span /><span /><span /></div>
      </div>
    </div>
  );
}
