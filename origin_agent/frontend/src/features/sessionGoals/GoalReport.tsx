import type { ReactElement } from "react";
import GoalMarkdown from "./GoalMarkdown";
import { goalLabels } from "./labels";
import type { GoalDetailInfo } from "./types";

export default function GoalReport({ goal, transferred }: { goal: GoalDetailInfo; transferred: boolean }): ReactElement {
  const empty = transferred ? goalLabels.snapshotReport : goal.status === "running" ? goalLabels.pendingReport : goalLabels.noReport;
  return <section className="goals-report" aria-label={goalLabels.report}>
    <h4>{goalLabels.report}</h4>
    {goal.close_reason && <p className="goals-note"><strong>{goalLabels.closeReason}: </strong>{goal.close_reason}</p>}
    {goal.report === null ? <p className="goals-muted">{empty}</p> : <GoalMarkdown content={goal.report} />}
  </section>;
}
