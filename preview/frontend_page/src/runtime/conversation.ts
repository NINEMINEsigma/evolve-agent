import type { PreviewRuntime, PreviewUserInput, PreviewDraft } from "../types";
import type { SubagentMessage, SubagentSession, SubagentUpdate } from "@origin/types";
import type { HistoryContentRowDto } from "@origin/features/chat/types";
import { toolCardLiveId } from "@origin/features/chat/toolCards";
import { PREVIEW } from "../constants";
import { pauseFor } from "./events";
import { reportPreviewFault } from "./faults";
import { resolveAgentRouting, resolveUserRouting, validResponseTargets } from "./routing";
import labels from "../content/zh-CN.json";

interface ScriptedInput extends PreviewUserInput {
  responses: string[];
}

export function syncHistory(runtime: PreviewRuntime, id: string): void {
  const session = runtime.store.session(id);
  runtime.events.emitSession(id, { type: "history_sync", session_id: id, history_count: session.historyCount,
    processing: session.activity !== null, agents: [...session.runtimeAgents],
    usage: structuredClone(session.usage) });
}

function linkRow(runtime: PreviewRuntime, id: string, streamId: string, row: HistoryContentRowDto, liveId?: string): void {
  runtime.events.emitSession(id, { type: "system", session_id: id, content: JSON.stringify({ stream_meta: {
    ...(row.row_kind === "message" ? { stream_id: streamId, history_index: row.history_index } : {}),
    ...(row.visible_characters != null ? { visible_characters: row.visible_characters } : {}),
    ...(row.response_characters != null ? { response_characters: row.response_characters } : {}),
    live_history_links: liveId ? [{ live_id: liveId, history_row_id: row.row_id }] : [],
  } }) });
}

function scriptedContent(author: string, invocation: number): string {
  switch (author) {
    case "Design":
      return invocation === 0 ? labels.script.agentReplies.design : labels.script.agentReplies.designFollowUp;
    case "Research":
      return labels.script.agentReplies.research;
    case "Editor":
      return labels.script.agentReplies.editor;
    default:
      return labels.script.reply;
  }
}

async function runScriptedReply(
  runtime: PreviewRuntime, sessionId: string, input: ScriptedInput, signal: AbortSignal,
): Promise<void> {
  signal.throwIfAborted();
  const session = runtime.store.writable(sessionId);
  while (runtime.paused || session.confirm !== null || session.ask !== null) await pauseFor(80, signal);
  if (input.profileName) session.profileName = input.profileName;
  const profile = runtime.store.profiles.find((item) => item.name === session.profileName);
  if (!profile) throw new Error("Preview request Profile is unavailable");
  const roster = [...session.runtimeAgents];
  const queue = [...input.responses];
  if (!queue.length) return;
  const pendingMap = new Map<string, Set<string>>();
  const callbackCount = new Map<string, number>();
  const invocations = new Map<string, number>();
  const activityId = runtime.store.nextId("activity");
  const activitySource: "user_message" | "regenerate" = input.regenerate ? "regenerate" : "user_message";
  let activityRevision = 0;
  const maxSteps = Math.max(1, roster.length) * PREVIEW.cascadeDepth;
  let step = 0;
  let requireToolCall = input.requireToolCall === true;
  while (queue.length && step < maxSteps) {
    signal.throwIfAborted();
    const author = queue.shift()!;
    step += 1;
    const invocation = invocations.get(author) ?? 0;
    invocations.set(author, invocation + 1);
    const content = scriptedContent(author, invocation);
    const routing = resolveAgentRouting(content, roster);
    const responseCharacters = routing.responseCharacters.length ? routing.responseCharacters : null;
    const streamId = runtime.store.nextId("stream");
    session.activity = {
      activity_id: activityId, revision: ++activityRevision, source: activitySource,
      phase: "waiting_first_token", stream_id: streamId, character_name: author,
    };
    syncHistory(runtime, sessionId);
    await pauseFor(160, signal);
    if (session.activity) session.activity.phase = "streaming";
    const draft: PreviewDraft = {
      streamId, author, content: "", reasoning: labels.script.reasoning,
      visibleCharacters: routing.visibleCharacters, responseCharacters,
    };
    runtime.store.drafts.set(sessionId, draft);
    runtime.events.emitSession(sessionId, { type: "stream_delta", session_id: sessionId, stream_id: streamId,
      character_name: author, reasoning_delta: labels.script.reasoning });
    if (requireToolCall) {
      requireToolCall = false;
      const toolId = runtime.store.nextId("tool");
      runtime.events.emitSession(sessionId, { type: "tool_call", session_id: sessionId, tool_call_id: toolId, tool: "Write",
        args: { path: "ws:reports/brief.md", content: labels.script.toolResult }, character_name: author });
      const tool = runtime.store.appendTool(sessionId, toolId, labels.script.toolResult, author);
      const report = runtime.store.files.get("reports/brief.md");
      if (report) report.content = labels.script.toolResult;
      runtime.events.emitSession(sessionId, { type: "tool_result", session_id: sessionId, tool_call_id: toolId, tool: "Write",
        result: labels.script.toolResult, index: tool.tool_card?.result_history_index ?? undefined,
        is_error: tool.tool_card?.is_error ?? false, character_name: author });
      linkRow(runtime, sessionId, streamId, tool, toolCardLiveId(toolId));
    }
    for (let offset = 0; offset < content.length; offset += PREVIEW.chunkChars) {
      while (runtime.paused) await pauseFor(80, signal);
      signal.throwIfAborted();
      const delta = content.slice(offset, offset + PREVIEW.chunkChars);
      draft.content += delta;
      runtime.events.emitSession(sessionId, { type: "stream_delta", session_id: sessionId, stream_id: streamId,
        character_name: author, delta });
      await pauseFor(PREVIEW.chunkDelayMs, signal);
    }
    signal.throwIfAborted();
    const row = runtime.store.appendMessage(sessionId, "assistant", content, author, {
      displayStreamId: streamId,
      visibleCharacters: routing.visibleCharacters,
      responseCharacters,
    });
    row.reasoning_content = labels.script.reasoning;
    row.metrics = { reasoning_duration_ms: 640, content_duration_ms: 2600, completion_tokens: 248, tokens_per_second: 95.4 };
    const previous = Object.prototype.hasOwnProperty.call(session.usage.agents, author) ? session.usage.agents[author] : null;
    session.usage = { ...session.usage, revision: session.usage.revision + 1,
      token_usage: session.usage.token_usage + 1600,
      agents: { ...session.usage.agents, [author]: { prompt_tokens: (previous?.prompt_tokens ?? 0) + 820,
        max_context_tokens: profile.max_context_tokens, model: profile.model } } };
    linkRow(runtime, sessionId, streamId, row, streamId);
    runtime.events.emitSession(sessionId, { type: "stream_done", session_id: sessionId, stream_id: streamId,
      content, finish_reason: "stop", metrics: row.metrics });
    runtime.store.drafts.delete(sessionId);
    syncHistory(runtime, sessionId);

    const validTargets = new Set(routing.responseCharacters.filter((name) => roster.includes(name) && name !== author));
    if (validTargets.size) {
      pendingMap.set(author, validTargets);
      if (!callbackCount.has(author)) callbackCount.set(author, 0);
    }
    for (const name of routing.responseCharacters) {
      if (!roster.includes(name) || name === author) continue;
      const existing = queue.indexOf(name);
      if (existing >= 0) { queue.splice(existing, 1); queue.unshift(name); }
      else queue.push(name);
    }
    for (const [initiator, pending] of [...pendingMap]) {
      pending.delete(author);
      if (!pending.size && (callbackCount.get(initiator) ?? 0) === 0) {
        const index = queue.indexOf(initiator);
        if (index >= 0) queue.splice(index, 1);
        queue.unshift(initiator);
        callbackCount.set(initiator, 1);
      }
    }
  }
  session.activity = null;
  syncHistory(runtime, sessionId);
}

export function finishInterruptedReply(runtime: PreviewRuntime, id: string): void {
  const session = runtime.store.session(id);
  const draft = runtime.store.drafts.get(id);
  const streamId = draft?.streamId ?? session.activity?.stream_id;
  if (draft?.content) {
    const row = runtime.store.appendMessage(id, "assistant", draft.content, draft.author, {
      displayStreamId: draft.streamId,
      visibleCharacters: draft.visibleCharacters,
      responseCharacters: draft.responseCharacters,
    });
    row.reasoning_content = draft.reasoning;
    linkRow(runtime, id, draft.streamId, row, draft.streamId);
  }
  if (streamId) runtime.events.emitSession(id, { type: "stream_done", session_id: id, stream_id: streamId, finish_reason: "interrupted", ...(draft?.content ? { content: draft.content } : {}) });
  runtime.store.drafts.delete(id);
  session.activity = null;
}

function publishChildUpdate(runtime: PreviewRuntime, parentId: string, child: SubagentSession, feedback: SubagentMessage[]): void {
  const parent = runtime.store.session(parentId);
  const update: SubagentUpdate = { ...child, feedback, _removed: false,
    publication_sequence: ++parent.subagentPublicationSequence };
  runtime.events.emitSession(parentId, { type: "subagent_update", session_id: parentId, result: JSON.stringify(update) });
}

export function enqueueSubagentReply(runtime: PreviewRuntime, parentId: string, childId: string, input: PreviewUserInput): void {
  const parent = runtime.store.writable(parentId);
  const child = parent.subagents[childId];
  const key = JSON.stringify(["subagent", parentId, childId]);
  runtime.events.enqueue(key, async (signal) => {
    signal.throwIfAborted();
    const user: SubagentMessage = { role: "user", content: input.content, character_name: "end-user",
      history_index: child.feedback.length, context_ready: true, message_suffix: null, dynamic_message_suffix: null };
    child.feedback.push(user);
    const revision = (child.reply_wait?.revision ?? 0) + 1;
    child.reply_wait = { waiting: true, revision };
    const feedback: SubagentMessage[] = [];
    try {
      publishChildUpdate(runtime, parentId, child, [user]);
      await pauseFor(PREVIEW.subagentReplyDelayMs, signal);
      while (runtime.paused) await pauseFor(PREVIEW.chunkDelayMs, signal);
      signal.throwIfAborted();
      const reply: SubagentMessage = { role: "assistant", content: labels.script.reply, character_name: child.name };
      child.feedback.push(reply);
      feedback.push(reply);
    } finally {
      child.reply_wait = { waiting: false, revision: revision + 1 };
      if (!runtime.disposed && runtime.store.sessions.get(parentId) === parent) {
        publishChildUpdate(runtime, parentId, child, feedback);
      }
    }
  }, (error) => reportPreviewFault({ code: "script", path: parentId,
    message: error instanceof Error ? error.message : "Child script failed" }), parentId);
}

export function enqueueReply(runtime: PreviewRuntime, id: string, input: PreviewUserInput): void {
  const session = runtime.store.writable(id);
  const routing = resolveUserRouting(input.content, session.runtimeAgents, input.visibleCharacters, input.responseCharacters);
  const responses = validResponseTargets(routing.responseCharacters, session.runtimeAgents);
  // 接收即提交并回显用户输入；回复执行可以排队，中断不会丢掉待确认消息。
  if (!input.regenerate) {
    const user = runtime.store.appendMessage(id, "user", input.content, input.characterName || "end-user", {
      visibleCharacters: routing.visibleCharacters,
      responseCharacters: routing.responseCharacters,
    });
    runtime.events.emitSession(id, { type: "user_message", session_id: id, content: user.content,
      character_name: user.character_name ?? "end-user", client_message_id: input.clientMessageId, index: user.history_index,
      visible_characters: routing.visibleCharacters,
      response_characters: routing.responseCharacters.length ? routing.responseCharacters : undefined });
    syncHistory(runtime, id);
  }
  if (!responses.length) return;
  runtime.events.enqueue(id, (signal) => runScriptedReply(runtime, id, { ...input, responses }, signal), (error) => {
    const current = runtime.store.sessions.get(id);
    if (current) { current.activity = null; syncHistory(runtime, id); }
    reportPreviewFault({ code: "script", path: id, message: error instanceof Error ? error.message : "Script failed" });
  });
}
