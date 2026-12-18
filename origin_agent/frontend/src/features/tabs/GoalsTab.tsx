import type { ReactElement } from "react";
import GoalsPanel from "../sessionGoals/GoalsPanel";
import type { TabRenderContext } from "./registry";
import "../../styles/session-goals.css";

export default function GoalsTab({ ctx }: { ctx: TabRenderContext }): ReactElement {
  return <GoalsPanel key={ctx.ws.sessionId} activeTab={ctx.activeTab === "goals"} goals={ctx.goals} onOpenSession={ctx.ws.switchSession} />;
}
