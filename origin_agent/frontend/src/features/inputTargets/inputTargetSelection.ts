import type { SubagentSession } from "../../types";
import { ALL_INPUT_CHARACTERS } from "../../constants/inputTargets";
import { NO_CHARACTER_SELECTION } from "../../constants/session";
import type { InputTargetEnvironment, InputTargetResolution, InputTargetSelection, InputTargetScope, SubagentTargetSnapshot } from "./types";
import labels from "./inputTargetMessages.json";

export function sameTargetScope(left: InputTargetScope, right: InputTargetScope): boolean {
  return left.sessionId === right.sessionId && left.epoch === right.epoch;
}

export function isInteractiveSubagent(session: SubagentSession): boolean {
  return session.status === "running" && session.interactive !== false;
}

export function subagentInputBlock(
  scope: InputTargetScope, snapshot: SubagentTargetSnapshot, subagentId: string,
): "syncing" | "error" | "unavailable" | null {
  if (!sameTargetScope(scope, snapshot.scope)) return "syncing";
  const session = snapshot.sessions[subagentId];
  if (snapshot.confirmedUnavailableIds.has(subagentId)
    || (session && !isInteractiveSubagent(session))
    || (!session && snapshot.status === "ready")) return "unavailable";
  if (session && snapshot.confirmedRunningIds.has(subagentId)) return null;
  return snapshot.status === "error" ? "error" : "syncing";
}

function sameInputTargetSelection(left: InputTargetSelection, right: InputTargetSelection): boolean {
  const equal = (a: string[], b: string[]) => a.length === b.length && a.every((value, index) => value === b[index]);
  return equal(left.visibleCharacters, right.visibleCharacters) && equal(left.responseCharacters, right.responseCharacters);
}

export function reconcileInputTargetSelection(
  original: InputTargetSelection, environment: InputTargetEnvironment,
): InputTargetResolution {
  const selection: InputTargetSelection = {
    visibleCharacters: [...new Set(original.visibleCharacters)],
    responseCharacters: [...new Set(original.responseCharacters)],
  };
  const changeReasons: string[] = [];
  const { scope, roster } = environment;
  let blockedReason: string | null = null;
  if (sameTargetScope(scope, roster.scope) && roster.status === "ready") {
    if (!roster.names.length) {
      selection.visibleCharacters = [ALL_INPUT_CHARACTERS];
      selection.responseCharacters = [];
      if (!sameInputTargetSelection(original, selection)) changeReasons.push(labels.normalMode);
    } else {
      const clean = (values: string[]) => values.filter((name) =>
        name === ALL_INPUT_CHARACTERS || roster.names.includes(name));
      selection.visibleCharacters = clean(selection.visibleCharacters);
      selection.responseCharacters = clean(selection.responseCharacters);
      const lostResponses = original.responseCharacters.length > 0 && selection.responseCharacters.length === 0;
      if (lostResponses) {
        const name = environment.mainIdentity?.character_name;
        if (environment.identitySessionId !== scope.sessionId || !name || !roster.names.includes(name)) {
          blockedReason = labels.syncIdentity;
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
    blockedReason = labels.syncRoster;
  }
  const changed = !sameInputTargetSelection(original, selection);
  if (changed && !changeReasons.length) changeReasons.push(labels.remainingCharacters);
  return { selection, changed, blockedReason, changeReasons };
}
