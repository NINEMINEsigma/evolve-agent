import type { ReactElement } from "react";
import { formatGoalLabel, goalLabels, goalStatusLabel } from "./labels";
import type { TodoStatus, TodoStatusCounts } from "./types";

const order: readonly TodoStatus[] = ["pending", "in_progress", "completed", "cancelled"];

/** Native presentation of authoritative counts, independent of the paginated list. */
export default function TodoStatusOverview({ counts, revision }: {
  counts: TodoStatusCounts | null; revision: number | null;
}): ReactElement {
  const total = counts ? counts.pending + counts.in_progress + counts.completed + counts.cancelled : 0;
  return <section className="goals-overview goals-section" aria-label={goalLabels.overviewLabel}>
    <h3>{counts ? total > 0 ? formatGoalLabel(goalLabels.overviewTitle, { total, open: counts.pending + counts.in_progress })
      : goalLabels.overviewEmpty : goalLabels.overviewUnknown}</h3>
    {counts && total > 0 && <dl className="goal-count-chart">{order.map((name) => {
      const count = counts[name], percentage = count / total * 100;
      return <div className="goal-count-row" data-status={name} key={name}>
        <dt>{goalStatusLabel(name)}</dt><dd><div className="goal-count-value"><strong>{count}<small> {goalLabels.countUnit}</small></strong>
          <span className="goals-muted">{percentage.toFixed(1)}%</span></div>
          <div className="goal-count-track" aria-hidden="true"><span style={{ width: `${percentage}%` }} /></div></dd>
      </div>;
    })}</dl>}
    {counts && revision !== null && <p className="goals-source">{formatGoalLabel(goalLabels.overviewSource, { revision })}</p>}
  </section>;
}
