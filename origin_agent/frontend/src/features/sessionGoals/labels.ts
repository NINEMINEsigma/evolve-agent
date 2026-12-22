import raw from "./labels.json?raw";
import type { GoalCancelResponse } from "./types";

function text(value: unknown): string {
  if (typeof value !== "string" || !value) throw new Error("Invalid goal label resource");
  return value;
}
function strings(value: unknown): Record<string, string> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid goal label dictionary");
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, text(item)]));
}
export interface GoalLabels {
  title: string; summaryHint: string; refresh: string; loading: string; confirmingSession: string;
  readFailed: string; retry: string; empty: string; currentGoal: string; noCurrentGoal: string;
  waitingCron: string; running: string; cancel: string; keepGoal: string; cancelConfirm: string; cancelling: string;
  cancelSuccess: string; cancelGoalStopped: string; cancelUnconfirmed: string; cancelFailed: string;
  cancelNoInterrupt: string; cancelAlreadyClosed: string; goalState: string; interruptResult: string; noCancel: string;
  todos: string; goalTodos: string; inActiveGoal: string; goalHistory: string; historyHint: string;
  journal: string; sessionJournal: string; selectedJournal: string; journalFilter: string; journalEmpty: string;
  report: string; noReport: string; pendingReport: string; snapshotReport: string; closeReason: string; objective: string;
  readOnly: string; continuationDeleted: string; continuationSnapshot: string; continuationOpen: string;
  stalePage: string; loadMore: string; loadOlder: string; loadNew: string; journalGap: string; allJournalLoaded: string;
  overviewTitle: string; overviewHint: string; overviewSource: string; overviewEmpty: string;
  overviewUnknown: string; overviewLabel: string; countUnit: string; processedCounts: string; pageCounts: string;
  cancelReason: string; actor: string; before: string; after: string; none: string; todoChanges: string;
  titleChanges: string; objectiveChanges: string; orderChanges: string; created: string; deleted: string; changed: string;
  associatedAdded: string; associatedRemoved: string; snapshot: string; todoId: string;
  status: Record<string, string>; interrupt: Record<string, string>; kinds: Record<string, string>;
  previewTitle: string; previewTodos: string; previewJournal: string; previewNone: string;
}
const data = JSON.parse(raw) as Record<string, unknown>;
export const goalLabels: GoalLabels = {
  title: text(data.title), summaryHint: text(data.summaryHint), refresh: text(data.refresh), loading: text(data.loading), confirmingSession: text(data.confirmingSession),
  readFailed: text(data.readFailed), retry: text(data.retry), empty: text(data.empty), currentGoal: text(data.currentGoal), noCurrentGoal: text(data.noCurrentGoal),
  waitingCron: text(data.waitingCron), running: text(data.running), cancel: text(data.cancel), keepGoal: text(data.keepGoal), cancelConfirm: text(data.cancelConfirm), cancelling: text(data.cancelling),
  cancelSuccess: text(data.cancelSuccess), cancelGoalStopped: text(data.cancelGoalStopped), cancelUnconfirmed: text(data.cancelUnconfirmed), cancelFailed: text(data.cancelFailed),
  cancelNoInterrupt: text(data.cancelNoInterrupt), cancelAlreadyClosed: text(data.cancelAlreadyClosed), goalState: text(data.goalState), interruptResult: text(data.interruptResult), noCancel: text(data.noCancel),
  todos: text(data.todos), goalTodos: text(data.goalTodos), inActiveGoal: text(data.inActiveGoal), goalHistory: text(data.goalHistory), historyHint: text(data.historyHint),
  journal: text(data.journal), sessionJournal: text(data.sessionJournal), selectedJournal: text(data.selectedJournal), journalFilter: text(data.journalFilter), journalEmpty: text(data.journalEmpty),
  report: text(data.report), noReport: text(data.noReport), pendingReport: text(data.pendingReport), snapshotReport: text(data.snapshotReport), closeReason: text(data.closeReason), objective: text(data.objective),
  readOnly: text(data.readOnly), continuationDeleted: text(data.continuationDeleted), continuationSnapshot: text(data.continuationSnapshot), continuationOpen: text(data.continuationOpen),
  stalePage: text(data.stalePage), loadMore: text(data.loadMore), loadOlder: text(data.loadOlder), loadNew: text(data.loadNew), journalGap: text(data.journalGap), allJournalLoaded: text(data.allJournalLoaded),
  overviewTitle: text(data.overviewTitle), overviewHint: text(data.overviewHint), overviewSource: text(data.overviewSource), overviewEmpty: text(data.overviewEmpty),
  overviewUnknown: text(data.overviewUnknown), overviewLabel: text(data.overviewLabel), countUnit: text(data.countUnit), processedCounts: text(data.processedCounts), pageCounts: text(data.pageCounts),
  cancelReason: text(data.cancelReason), actor: text(data.actor), before: text(data.before), after: text(data.after), none: text(data.none), todoChanges: text(data.todoChanges),
  titleChanges: text(data.titleChanges), objectiveChanges: text(data.objectiveChanges), orderChanges: text(data.orderChanges), created: text(data.created), deleted: text(data.deleted), changed: text(data.changed),
  associatedAdded: text(data.associatedAdded), associatedRemoved: text(data.associatedRemoved), snapshot: text(data.snapshot), todoId: text(data.todoId),
  status: strings(data.status), interrupt: strings(data.interrupt), kinds: strings(data.kinds),
  previewTitle: text(data.previewTitle), previewTodos: text(data.previewTodos), previewJournal: text(data.previewJournal), previewNone: text(data.previewNone),
};
export const goalStatusLabel = (status: string): string => goalLabels.status[status] ?? status;
export const goalKindLabel = (kind: string): string => goalLabels.kinds[kind] ?? kind;
export function formatGoalLabel(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{([a-z]+)\}/g, (_match, key: string) => {
    if (values[key] === undefined) throw new Error(`Missing goal label value: ${key}`);
    return String(values[key]);
  });
}
export function formatCancelNotice(result: GoalCancelResponse): string {
  const state = `${goalLabels.goalState}: ${goalStatusLabel(result.status)}`;
  const changed = result.changed ? "" : ` ${goalLabels.cancelAlreadyClosed}`;
  if (result.interrupt === null) return `${state}.${changed} ${goalLabels.cancelNoInterrupt}`;
  const interrupt = `${goalLabels.interruptResult}: ${goalLabels.interrupt[result.interrupt.status] ?? result.interrupt.status}`;
  return `${state}.${changed} ${interrupt}${result.interrupt.error ? ` — ${result.interrupt.error}` : ""}`;
}
