import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { usePersistentSessionState } from "../../hooks/usePersistentSessionState";
import { STORAGE_KEYS } from "../../constants/storage";
import { ALL_INPUT_CHARACTERS, MAIN_INPUT_TARGET } from "../../constants/inputTargets";
import { isInteractiveSubagent, reconcileInputTargetSelection, sameInputTargetSelection, sameTargetScope } from "./inputTargetSelection";
import type { InputTargetController, InputTargetSelection, UseInputTargetSelectionOptions } from "./types";
import labels from "./inputTargetMessages.json";

export function useInputTargetSelection(options: UseInputTargetSelectionOptions): InputTargetController {
  const { sessionId, environment, readEnvironment, onNotice } = options;
  const [targetSessions, storeTargets] = usePersistentSessionState<string[]>(STORAGE_KEYS.TARGET_SESSIONS, sessionId, [MAIN_INPUT_TARGET]);
  const [visibleCharacters, storeVisible] = usePersistentSessionState<string[]>(STORAGE_KEYS.VISIBLE_CHARACTERS, sessionId, [ALL_INPUT_CHARACTERS]);
  const [responseCharacters, storeResponse] = usePersistentSessionState<string[]>(STORAGE_KEYS.RESPONSE_CHARACTERS, sessionId, []);
  const selection = useMemo(() => ({ targetSessions, visibleCharacters, responseCharacters }),
    [targetSessions, visibleCharacters, responseCharacters]);
  const currentRef = useRef({ sessionId, selection });
  const noticeRef = useRef("");
  useEffect(() => { noticeRef.current = ""; }, [sessionId]);
  useLayoutEffect(() => {
    currentRef.current = { sessionId, selection };
  }, [sessionId, selection]);
  const commit = useCallback((next: InputTargetSelection) => {
    if (currentRef.current.sessionId !== sessionId) return;
    currentRef.current = { sessionId, selection: next };
    storeTargets(next.targetSessions);
    storeVisible(next.visibleCharacters);
    storeResponse(next.responseCharacters);
  }, [sessionId, storeTargets, storeVisible, storeResponse]);
  const notifyChange = useCallback((previous: InputTargetSelection, next: InputTargetSelection, reasons: string[]) => {
    const scope = readEnvironment().scope;
    const fingerprint = JSON.stringify([scope.sessionId, scope.epoch, previous, next]);
    if (!reasons.length || noticeRef.current === fingerprint) return;
    noticeRef.current = fingerprint;
    onNotice({ kind: "warning", message: reasons.join(" ") });
  }, [readEnvironment, onNotice]);
  useEffect(() => {
    if (!sessionId || environment.scope.sessionId !== sessionId || currentRef.current.sessionId !== sessionId) return;
    const previous = currentRef.current.selection;
    const resolved = reconcileInputTargetSelection(previous, readEnvironment());
    if (resolved.changed) {
      commit(resolved.selection);
      notifyChange(previous, resolved.selection, resolved.changeReasons);
    }
  }, [sessionId, environment, readEnvironment, commit, notifyChange]);
  const setTargetSessions = useCallback<InputTargetController["setTargetSessions"]>((next) => {
    if (currentRef.current.sessionId !== sessionId) return;
    const old = currentRef.current.selection;
    const targets = typeof next === "function" ? next(old.targetSessions) : next;
    commit({ ...old, targetSessions: targets.length ? targets : [MAIN_INPUT_TARGET] });
  }, [sessionId, commit]);
  const toggleAgentState = useCallback((name: string) => {
    if (currentRef.current.sessionId !== sessionId) return;
    const old = currentRef.current.selection;
    const names = readEnvironment().roster.names;
    let visible = old.visibleCharacters.includes(ALL_INPUT_CHARACTERS) ? [...names] : [...old.visibleCharacters];
    let response = [...old.responseCharacters];
    if (!visible.includes(name) && !response.includes(name)) visible.push(name);
    else if (visible.includes(name) && !response.includes(name)) response.push(name);
    else {
      visible = visible.filter((item) => item !== name);
      response = response.filter((item) => item !== name);
    }
    commit({ ...old, visibleCharacters: names.length && names.every((item) => visible.includes(item))
      ? [ALL_INPUT_CHARACTERS] : visible, responseCharacters: response });
  }, [sessionId, readEnvironment, commit]);
  const prepareSend = useCallback(() => {
    const latest = readEnvironment();
    if (!sessionId || latest.scope.sessionId !== sessionId || currentRef.current.sessionId !== sessionId) return null;
    const old = currentRef.current.selection;
    const resolved = reconcileInputTargetSelection(old, latest);
    const targetsChanged = old.targetSessions.length !== resolved.selection.targetSessions.length
      || old.targetSessions.some((id, index) => id !== resolved.selection.targetSessions[index]);
    const relevantChange = targetsChanged || (resolved.selection.targetSessions.includes(MAIN_INPUT_TARGET)
      && !sameInputTargetSelection(old, resolved.selection));
    if (resolved.changed) {
      commit(resolved.selection);
      notifyChange(old, resolved.selection, resolved.changeReasons);
    }
    if (relevantChange) return null;
    if (resolved.blockedReason) {
      onNotice({ kind: "warning", message: resolved.blockedReason });
      return null;
    }
    return resolved.selection;
  }, [sessionId, readEnvironment, commit, notifyChange, onNotice]);
  const resolved = reconcileInputTargetSelection(selection, environment);
  const subagents = environment.subagents;
  const targetOptions = [{ id: MAIN_INPUT_TARGET, name: labels.main },
    ...Object.values(subagents.sessions).filter((item) => sameTargetScope(subagents.scope, environment.scope)
      && subagents.confirmedRunningIds.has(item.session_id) && isInteractiveSubagent(item))
      .sort((left, right) => left.session_id.localeCompare(right.session_id))
      .map((item) => ({ id: item.session_id, name: item.name || item.session_id })),
  ];
  return { selection, targetOptions, blockedReason: resolved.blockedReason, setTargetSessions, toggleAgentState, prepareSend };
}
