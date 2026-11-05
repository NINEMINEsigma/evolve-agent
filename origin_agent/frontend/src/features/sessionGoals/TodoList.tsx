import type { ReactElement } from "react";
import { formatGoalLabel, goalLabels, goalStatusLabel } from "./labels";
import type { GoalReadStatus, GoalTodoSnapshot, SessionTodosPage } from "./types";

export function TodoSnapshotList({ items }: { items: readonly GoalTodoSnapshot[] }): ReactElement {
  return <div className="goals-todos">{items.map((todo) => <article className="goal-todo-item" key={todo.todo_id}>
    <span className={`goal-status goal-status-${todo.status}`}>{goalStatusLabel(todo.status)}</span>
    <div className="goal-todo-content"><p>{todo.content}</p>
      {todo.cancel_reason && <p className="goals-muted">{goalLabels.cancelReason}: {todo.cancel_reason}</p>}
      <small className="goal-identity">{goalLabels.todoId}: {todo.todo_id}</small>
    </div>
  </article>)}</div>;
}
export default function TodoList({ page, status, onMore, onRefresh, activeGoalCount }: {
  page: SessionTodosPage | null;
  status: GoalReadStatus;
  onMore: () => Promise<void>;
  onRefresh: () => Promise<void>;
  activeGoalCount?: number;
}): ReactElement {
  const items = page?.items.filter((item) => activeGoalCount === undefined || item.in_active_goal) ?? [];
  const total = activeGoalCount ?? page?.total;
  const hasMore = page !== null && page.items.length < page.total
    && (activeGoalCount === undefined || items.length < activeGoalCount);
  return <div className="goals-todos" aria-busy={status.loading}>
    {status.error && <div className="goals-error" role="status"><p>{status.error}</p>
      <button type="button" disabled={status.loading} onClick={() => void onRefresh()}>{goalLabels.retry}</button></div>}
    {status.stale && <p className="goals-muted">{goalLabels.stalePage}</p>}
    {items.map(({ todo, in_active_goal }) => <article className="goal-todo-item" key={todo.id}>
      <span className={`goal-status goal-status-${todo.status}`}>{goalStatusLabel(todo.status)}</span>
      <div className="goal-todo-content"><p>{todo.content}</p>
        {in_active_goal && activeGoalCount === undefined && <small className="goal-todo-association">{goalLabels.inActiveGoal}</small>}
        {todo.cancel_reason && <p className="goals-muted">{goalLabels.cancelReason}: {todo.cancel_reason}</p>}
      </div>
    </article>)}
    {page && total !== undefined && <small>{formatGoalLabel(goalLabels.pageCounts, { loaded: items.length, total })}</small>}
    {hasMore && <button type="button" className="goals-more-button"
      disabled={status.loading} onClick={() => void onMore()}>{status.loading ? goalLabels.loading : goalLabels.loadMore}</button>}
    {!page && status.loading && <p className="goals-muted">{goalLabels.loading}</p>}
  </div>;
}
