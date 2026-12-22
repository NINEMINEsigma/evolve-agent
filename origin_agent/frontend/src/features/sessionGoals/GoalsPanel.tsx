import { useEffect, useId, useRef, useState, type ReactElement } from "react";
import ConfirmationDialog from "../../components/primitives/ConfirmationDialog";
import TodoList, { TodoSnapshotList } from "./TodoList";
import { GoalJournal } from "./GoalJournal";
import GoalReport from "./GoalReport";
import TodoStatusOverview from "./TodoStatusOverview";
import { formatGoalLabel, goalLabels, goalStatusLabel } from "./labels";
import type { GoalReadStatus, UseSessionGoalsState } from "./types";

function ReadNotice({ status, onRefresh }: { status: GoalReadStatus; onRefresh: () => Promise<void> }): ReactElement | null {
  if (!status.error && !status.stale) return null;
  return <div className="goals-error" role="status"><p>{status.error ?? goalLabels.stalePage}</p>
    <button type="button" disabled={status.loading} onClick={() => void onRefresh()}>{goalLabels.retry}</button></div>;
}
function GoalChevron(): ReactElement {
  return <svg className="goal-history-chevron" width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
    <path d="m6 3 5 5-5 5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
  </svg>;
}
function JournalContent({ goals, goalId }: { goals: UseSessionGoalsState; goalId: string | null }): ReactElement {
  const mode = goalId === null ? "session" : "goal";
  if (goals.journalMode !== mode || (goalId !== null && goals.selectedGoalId !== goalId)) {
    return <p className="goals-muted">{goalLabels.loading}</p>;
  }
  return <GoalJournal entries={goals.journal} before={goals.journalBefore} hasMore={goals.journalHasMore} hasUnread={goals.journalHasUnread}
    mode={mode} canSelectGoal={goals.selectedGoalId !== null} status={goals.readStatus.journal} embedded showFilter={false}
    onModeChange={goals.setJournalMode} onOlder={goals.loadOlderJournal} onNew={goals.loadNewJournal} onRefresh={goals.refresh} />;
}
function GoalDetails({ goals, goalId, transferred }: {
  goals: UseSessionGoalsState; goalId: string; transferred: boolean;
}): ReactElement {
  const selected = goals.selectedGoal?.goal.id === goalId ? goals.selectedGoal : null;
  const showTodos = transferred || goals.summary?.active_goal?.id !== goalId;
  return <>
    <ReadNotice status={goals.readStatus.detail} onRefresh={goals.refresh} />
    {selected ? <section className="goals-detail" aria-busy={goals.readStatus.detail.loading}>
      <h4>{goalLabels.objective}</h4><p className="goals-objective">{selected.goal.objective}</p>
      {showTodos && <><h4>{goalLabels.goalTodos}</h4><ReadNotice status={goals.readStatus.goalTodos} onRefresh={goals.refresh} />
        <TodoSnapshotList items={goals.selectedGoalTodos?.items ?? []} />
        {!goals.selectedGoalTodos && !goals.readStatus.goalTodos.error && <p className="goals-muted">{goalLabels.loading}</p>}
        {goals.selectedGoalTodos && <p className="goals-muted">{formatGoalLabel(goalLabels.pageCounts,
          { loaded: goals.selectedGoalTodos.items.length, total: goals.selectedGoalTodos.total })}</p>}
        {goals.selectedGoalTodos && goals.selectedGoalTodos.items.length < goals.selectedGoalTodos.total && <button type="button"
          disabled={goals.readStatus.goalTodos.loading} onClick={() => void goals.loadMoreGoalTodos()}>{goalLabels.loadMore}</button>}
      </>}
      <GoalReport goal={selected.goal} transferred={transferred} />
    </section> : !goals.readStatus.detail.error && <p className="goals-muted">{goalLabels.loading}</p>}
    <JournalContent goals={goals} goalId={goalId} />
  </>;
}
export default function GoalsPanel({ activeTab, goals, onOpenSession }: {
  activeTab: boolean; goals: UseSessionGoalsState; onOpenSession: (sessionId: string) => void;
}): ReactElement {
  const disclosureId = useId();
  const [cancelTarget, setCancelTarget] = useState<string | null>(null);
  const active = goals.summary?.active_goal;
  const showCancel = activeTab && goals.canCancel && !goals.cancelling && cancelTarget !== null && cancelTarget === active?.id;
  useEffect(() => { if (!showCancel) setCancelTarget(null); }, [showCancel]);
  const [expandedGoalId, setExpandedGoalId] = useState<string | null>(null);
  const [sessionJournalOpen, setSessionJournalOpen] = useState(false);
  const toggleGoal = (id: string) => {
    if (expandedGoalId === id) { setExpandedGoalId(null); return; }
    setSessionJournalOpen(false);
    setExpandedGoalId(id);
    goals.selectGoal(id);
    goals.setJournalMode("goal");
  };
  const toggleSessionJournal = () => {
    if (sessionJournalOpen) { setSessionJournalOpen(false); return; }
    setExpandedGoalId(null);
    setSessionJournalOpen(true);
    goals.setJournalMode("session");
  };
  const readyScope = useRef<string | null>(null);
  const selected = goals.selectedGoal;
  const scope = `${goals.sessionId}:${goals.selectedGoalId ?? ""}:${goals.journalMode}`;
  const observedScope = useRef(scope);
  if (observedScope.current !== scope) {
    observedScope.current = scope;
    readyScope.current = null;
  }
  const baseReady = goals.summary !== null && goals.todos !== null && goals.history !== null
    && (goals.selectedGoalId === null || (selected !== null && goals.selectedGoalTodos !== null));
  if (baseReady && !goals.readStatus.journal.loading && !goals.readStatus.journal.error && !goals.readStatus.journal.stale) readyScope.current = scope;
  const loadState = baseReady && readyScope.current === scope ? "ready" : goals.error ? "error" : "loading";
  if (!goals.sessionId) return <div className="goals-panel" data-goals-load-state="loading"><p>{goalLabels.confirmingSession}</p></div>;
  const continuation = goals.summary?.continuation_session_id;
  const transferred = continuation !== null && continuation !== undefined;
  const summaryError = goals.error !== null && !Object.values(goals.readStatus).some((item) => item.error === goals.error);
  const currentTodos = goals.todos?.revision === goals.summary?.revision ? goals.todos : null;
  const currentTodoStatus = { ...goals.readStatus.todos,
    stale: goals.readStatus.todos.stale || (goals.todos !== null && currentTodos === null) };
  return <div className="goals-panel" data-goals-load-state={loadState}><div className="goals-content">
    <header className="goals-toolbar"><div><h2>{goalLabels.title}</h2><p>{goalLabels.summaryHint}</p></div>
      <button type="button" disabled={goals.loading} onClick={() => void goals.refresh()}>{goalLabels.refresh}</button></header>
    {summaryError && <div className="goals-error" role="status">{goals.error}</div>}
    {goals.summary?.readonly && <p className="goals-note">{goalLabels.readOnly}</p>}
    {transferred && <div className="goals-note"><p>{goalLabels.continuationSnapshot}</p>
      {goals.summary?.continuation_available === true && continuation && <button type="button" onClick={() => onOpenSession(continuation)}>{goalLabels.continuationOpen}</button>}
      {goals.summary?.continuation_available === false && <p>{goalLabels.continuationDeleted}</p>}</div>}
    <div className="goals-summary-grid">
      <section className={`goals-current goals-section${active && !transferred ? "" : " goals-current-empty"}`} aria-label={goalLabels.currentGoal}>
        <h3>{goalLabels.currentGoal}</h3>
        {active && !transferred ? <><div className="goals-current-title"><strong>{active.title}</strong>
          <span className={`goal-status goal-status-${active.status}`}>{goalStatusLabel(active.status)}</span></div>
          <p>{formatGoalLabel(goalLabels.processedCounts, { completed: active.completed_count, cancelled: active.cancelled_count, total: active.todo_count })}</p>
          <p className="goals-muted">{goals.summary?.waiting_for_cron ? goalLabels.waitingCron : goalLabels.running}</p>
          <button type="button" className="goals-cancel-button" disabled={goals.cancelling || !goals.canCancel}
            onClick={() => setCancelTarget(active.id)}>{goals.cancelling ? goalLabels.cancelling : goalLabels.cancel}</button>
          {showCancel && <ConfirmationDialog title={goalLabels.cancel} message={goalLabels.cancelConfirm}
            cancelLabel={goalLabels.keepGoal} confirmLabel={goalLabels.cancel}
            onCancel={() => setCancelTarget(null)} onConfirm={() => {
              setCancelTarget(null);
              void goals.cancelActiveGoal(active.id);
            }} />}
          <h4>{goalLabels.goalTodos}</h4>
          <TodoList page={currentTodos} status={currentTodoStatus} activeGoalCount={active.todo_count}
            onMore={goals.loadMoreTodos} onRefresh={goals.refresh} />
        </> : <p className="goals-muted">{transferred ? goalLabels.continuationSnapshot : goalLabels.noCurrentGoal}</p>}
        {goals.cancelNotice && <p className="goals-note" role="status" aria-live="polite">{goals.cancelNotice}</p>}
      </section>
      <TodoStatusOverview counts={goals.summary?.todo_counts ?? null} revision={goals.summary?.revision ?? null} />
    </div>
    {goals.summary?.goal_count === 0 && goals.todos?.total === 0 && <p className="goals-note">{goalLabels.empty}</p>}
    <div className="goals-columns">
      <section className="goals-section" aria-busy={goals.readStatus.history.loading}><h3>{goalLabels.goalHistory}</h3>
        <p className="goals-muted">{goalLabels.historyHint}</p>
        <ReadNotice status={goals.readStatus.history} onRefresh={goals.refresh} />
        <div className="goals-history">{goals.history?.items.map((goal) => {
          const expanded = expandedGoalId === goal.id;
          const headerId = `${disclosureId}-goal-${goal.id}`;
          const contentId = `${headerId}-content`;
          const showTodos = transferred || active?.id !== goal.id;
          const failed = goals.selectedGoalId === goal.id && (goals.readStatus.detail.error || (showTodos && goals.readStatus.goalTodos.error)
            || (goals.journalMode === "goal" && goals.readStatus.journal.error));
          return <article className="goal-history-entry" key={goal.id}>
            <button type="button" id={headerId} className="goal-history-item" aria-expanded={expanded}
              aria-controls={contentId} onClick={() => toggleGoal(goal.id)}>
              <GoalChevron /><strong>{goal.title}</strong><span className={`goal-status goal-status-${goal.status}`}>{goalStatusLabel(goal.status)}</span>
              <small>{formatGoalLabel(goalLabels.processedCounts, { completed: goal.completed_count, cancelled: goal.cancelled_count, total: goal.todo_count })}</small>
              {failed && <small className="goal-history-error">{goalLabels.readFailed}</small>}
            </button>
            <div className="goal-history-content" id={contentId} role="region" aria-labelledby={headerId} hidden={!expanded}>
              {expanded && (goals.selectedGoalId === goal.id ? <GoalDetails goals={goals} goalId={goal.id} transferred={transferred} />
                : <p className="goals-muted">{goalLabels.loading}</p>)}
            </div>
          </article>;
        })}</div>
        {goals.history?.next_before_sequence !== null && goals.history?.next_before_sequence !== undefined && <button type="button"
          className="goals-more-button" disabled={goals.readStatus.history.loading} onClick={() => void goals.loadMoreGoals()}>{goalLabels.loadMore}</button>}
      </section>
      <section className="goals-section goals-session-journal">
        <button type="button" id={`${disclosureId}-session`} className="goal-history-item" aria-expanded={sessionJournalOpen}
          aria-controls={`${disclosureId}-session-content`} onClick={toggleSessionJournal}>
          <GoalChevron /><strong>{goalLabels.sessionJournal} · {goalLabels.journal}</strong>
          {goals.journalMode === "session" && goals.readStatus.journal.error && <small className="goal-history-error">{goalLabels.readFailed}</small>}
        </button>
        <div className="goal-history-content" id={`${disclosureId}-session-content`} role="region"
          aria-labelledby={`${disclosureId}-session`} hidden={!sessionJournalOpen}>
          {sessionJournalOpen && <JournalContent goals={goals} goalId={null} />}
        </div>
      </section>
    </div>
  </div></div>;
}
