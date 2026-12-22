import type { ReactElement } from "react";
import GoalMarkdown from "./GoalMarkdown";
import { TodoSnapshotList } from "./TodoList";
import { goalKindLabel, goalLabels } from "./labels";
import type { GoalJournalEntry, GoalJournalMode, GoalReadStatus } from "./types";

interface GoalJournalProps {
  entries: readonly GoalJournalEntry[];
  before: number | null;
  hasMore: boolean;
  hasUnread: boolean;
  mode: GoalJournalMode;
  canSelectGoal: boolean;
  status: GoalReadStatus;
  onModeChange: (mode: GoalJournalMode) => void;
  onOlder: () => Promise<void>;
  onNew: () => Promise<void>;
  onRefresh: () => Promise<void>;
  embedded?: boolean;
  showFilter?: boolean;
}
function JournalFacts({ entry }: { entry: GoalJournalEntry }): ReactElement {
  const before = new Map(entry.before_todos.map((item) => [item.todo_id, item]));
  const after = new Map(entry.after_todos.map((item) => [item.todo_id, item]));
  const identities = [...new Set([...before.keys(), ...after.keys()])];
  const orderName = (id: string) => {
    const item = after.get(id) ?? before.get(id);
    return item ? `${item.content} (${id})` : id;
  };
  return <div className="goal-journal-facts">
    {(entry.before_title !== null || entry.after_title !== null) && <details className="ui-disclosure"><summary>{goalLabels.titleChanges}</summary>
      <p>{goalLabels.before}: {entry.before_title ?? goalLabels.none}</p><p>{goalLabels.after}: {entry.after_title ?? goalLabels.none}</p></details>}
    {(entry.before_objective !== null || entry.after_objective !== null) && <details className="ui-disclosure"><summary>{goalLabels.objectiveChanges}</summary>
      <p>{goalLabels.before}: {entry.before_objective ?? goalLabels.none}</p><p>{goalLabels.after}: {entry.after_objective ?? goalLabels.none}</p></details>}
    {identities.length > 0 && <details className="ui-disclosure"><summary>{goalLabels.todoChanges}</summary>{identities.map((id) => {
      const previous = before.get(id), next = after.get(id);
      const action = entry.kind === "todos_changed"
        ? previous ? next ? goalLabels.changed : goalLabels.deleted : goalLabels.created
        : entry.kind === "goal_changed"
          ? previous ? next ? goalLabels.changed : goalLabels.associatedRemoved : goalLabels.associatedAdded
          : goalLabels.snapshot;
      return <section className="goal-journal-diff" key={id}>
        <strong>{action}</strong>
        <div className="goal-fact-columns"><div><h5>{goalLabels.before}</h5>
          {previous ? <TodoSnapshotList items={[previous]} /> : <p>{goalLabels.none}</p>}</div>
          <div><h5>{goalLabels.after}</h5>{next ? <TodoSnapshotList items={[next]} /> : <p>{goalLabels.none}</p>}</div></div>
      </section>;
    })}</details>}
    {(entry.before_order.length > 0 || entry.after_order.length > 0) && <details className="ui-disclosure"><summary>{goalLabels.orderChanges}</summary>
      <div className="goal-fact-columns"><div><h5>{goalLabels.before}</h5><ol>{entry.before_order.map((id) => <li key={id}>{orderName(id)}</li>)}</ol></div>
        <div><h5>{goalLabels.after}</h5><ol>{entry.after_order.map((id) => <li key={id}>{orderName(id)}</li>)}</ol></div></div></details>}
  </div>;
}
export function GoalJournal({ entries, before, hasMore, hasUnread, mode, canSelectGoal, status,
  onModeChange, onOlder, onNew, onRefresh, embedded = false, showFilter = true }: GoalJournalProps): ReactElement {
  return <section className={`goals-journal ${embedded ? "goals-journal-embedded" : "goals-section"}`} aria-label={goalLabels.journal} aria-busy={status.loading}>
    <header className="goals-section-header"><h3>{goalLabels.journal}</h3>
      {showFilter && <div className="goal-journal-filter" role="group" aria-label={goalLabels.journalFilter}>
        <button type="button" aria-pressed={mode === "session"} onClick={() => onModeChange("session")}>{goalLabels.sessionJournal}</button>
        <button type="button" aria-pressed={mode === "goal"} disabled={!canSelectGoal} onClick={() => onModeChange("goal")}>{goalLabels.selectedJournal}</button>
      </div>}
    </header>
    {status.error && <div className="goals-error" role="status"><p>{status.error}</p>
      <button type="button" disabled={status.loading} onClick={() => void onRefresh()}>{goalLabels.retry}</button></div>}
    {hasUnread && <div className="goal-journal-warning"><p>{goalLabels.journalGap}</p>
      <button type="button" disabled={status.loading} onClick={() => void onNew()}>{goalLabels.loadNew}</button></div>}
    {!entries.length && <p className="goals-muted">{status.loading ? goalLabels.loading : goalLabels.journalEmpty}</p>}
    <div className="goal-journal-entries">{entries.map((entry) => <article className="goal-journal-entry" key={entry.sequence}>
      <header><strong>#{entry.sequence} · {goalKindLabel(entry.kind)}</strong><time dateTime={entry.timestamp}>{entry.timestamp}</time></header>
      <GoalMarkdown content={entry.note} />
      <small>{goalLabels.actor}: {entry.actor}</small>
      <JournalFacts entry={entry} />
    </article>)}</div>
    {hasMore && before !== null && <button type="button" className="goals-more-button" disabled={status.loading}
      onClick={() => void onOlder()}>{goalLabels.loadOlder}</button>}
    {!hasMore && entries.length > 0 && <p className="goals-muted">{goalLabels.allJournalLoaded}</p>}
  </section>;
}
