import type { SubagentSession } from "../../types";
import { ALL_INPUT_CHARACTERS, MAIN_INPUT_TARGET } from "../../constants/inputTargets";
import { NO_CHARACTER_SELECTION } from "../../constants/session";
import type { InputTargetEnvironment, InputTargetResolution, InputTargetSelection, InputTargetScope } from "./types";
import labels from "./inputTargetMessages.json";

export function sameTargetScope(left: InputTargetScope, right: InputTargetScope): boolean {
  return left.sessionId === right.sessionId && left.epoch === right.epoch;
}
export function isInteractiveSubagent(session: SubagentSession): boolean {
  return session.status === "running" && session.interactive !== false;
}
export function sameInputTargetSelection(left: InputTargetSelection, right: InputTargetSelection): boolean {
  const equal = (a: string[], b: string[]) => a.length === b.length && a.every((value, index) => value === b[index]);
  return equal(left.targetSessions, right.targetSessions) && equal(left.visibleCharacters, right.visibleCharacters)
    && equal(left.responseCharacters, right.responseCharacters);
}
export function reconcileInputTargetSelection(
  original: InputTargetSelection, environment: InputTargetEnvironment,
): InputTargetResolution {
  const selection: InputTargetSelection = {
    targetSessions: [...new Set(original.targetSessions.length ? original.targetSessions : [MAIN_INPUT_TARGET])],
    visibleCharacters: [...new Set(original.visibleCharacters)],
    responseCharacters: [...new Set(original.responseCharacters)],
  };
  const changeReasons: string[] = [];
  const { scope, subagents, roster } = environment;
  let subagentBlocked: string | null = null;
  if (sameTargetScope(scope, subagents.scope)) {
    selection.targetSessions = selection.targetSessions.filter((id) => {
      if (id === MAIN_INPUT_TARGET) return true;
      const session = subagents.sessions[id];
      if (subagents.confirmedUnavailableIds.has(id)
        || (subagents.status === "ready" && (!session || !isInteractiveSubagent(session)))) return false;
      if (!subagents.confirmedRunningIds.has(id) || !session || !isInteractiveSubagent(session)) {
        subagentBlocked = subagents.status === "error" ? labels.snapshotError : labels.syncSubagents;
      }
      return true;
    });
  } else if (selection.targetSessions.some((id) => id !== MAIN_INPUT_TARGET)) {
    subagentBlocked = labels.syncSubagents;
  }
  if (!selection.targetSessions.length) {
    selection.targetSessions = [MAIN_INPUT_TARGET];
    subagentBlocked = null;
    changeReasons.push(labels.restoredMain);
  } else if (selection.targetSessions.length !== original.targetSessions.length
    || selection.targetSessions.some((id, index) => id !== original.targetSessions[index])) {
    changeReasons.push(labels.remainingTargets);
  }
  let roleBlocked: string | null = null;
  if (sameTargetScope(scope, roster.scope) && roster.status === "ready") {
    if (!roster.names.length) {
      selection.visibleCharacters = [ALL_INPUT_CHARACTERS];
      selection.responseCharacters = [];
      if (!sameInputTargetSelection({ ...original, targetSessions: selection.targetSessions }, selection)) {
        changeReasons.push(labels.normalMode);
      }
    } else {
      const clean = (values: string[]) => values.filter((name) =>
        name === ALL_INPUT_CHARACTERS || roster.names.includes(name));
      selection.visibleCharacters = clean(selection.visibleCharacters);
      selection.responseCharacters = clean(selection.responseCharacters);
      const lostResponses = original.responseCharacters.length > 0 && selection.responseCharacters.length === 0;
      if (lostResponses) {
        const name = environment.mainIdentity?.character_name;
        if (environment.identitySessionId !== scope.sessionId || !name || !roster.names.includes(name)) {
          roleBlocked = labels.syncIdentity;
          // 身份未确认时不持久化猜测出的角色变化。
          selection.visibleCharacters = [...original.visibleCharacters];
          selection.responseCharacters = [...original.responseCharacters];
        } else {
          selection.responseCharacters = [name];
          if (!selection.visibleCharacters.includes(ALL_INPUT_CHARACTERS)
            && !selection.visibleCharacters.includes(name)) selection.visibleCharacters.push(name);
          changeReasons.push(labels.restoredCharacter);
        }
      } else if (original.visibleCharacters.length && !selection.visibleCharacters.length) {
        selection.visibleCharacters = [NO_CHARACTER_SELECTION];
      }
    }
  } else {
    roleBlocked = labels.syncRoster;
  }
  const changed = !sameInputTargetSelection(original, selection);
  if (changed && !changeReasons.length) changeReasons.push(labels.remainingTargets);
  return {
    selection,
    changed,
    blockedReason: subagentBlocked || (selection.targetSessions.includes(MAIN_INPUT_TARGET) ? roleBlocked : null),
    changeReasons,
  };
}
