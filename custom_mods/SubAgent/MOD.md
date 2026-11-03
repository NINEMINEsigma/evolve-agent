# Ordinary Sub-Agents

Use an ordinary sub-Agent for a role with its own LLM context and conversation that may continue across multiple exchanges. This is distinct from a one-shot temporary Agent and from participants sharing a multi-Agent main session.

## Choose how to do the work

This section guides a main Agent whose current tool scope permits delegation. Ordinary sub-Agents and temporary Agents must not use it to spawn further Agents. Shared-history multi-Agent participation is a different conversation model, not a prerequisite for delegating a task.

Before a substantial investigation or implementation, identify work with its own inputs, boundaries, and deliverable. Prefer delegation when an independent context, specialist role, or parallel execution provides a concrete benefit. A user need not explicitly request a sub-Agent. Keep small, tightly coupled operations local; do not create assignments merely to increase the Agent count.

| Work characteristics | Preferred approach | Examples and boundaries |
|---|---|---|
| Self-contained, one-shot, available safe tools, text result | Temporary Agent through RunTaskAgent; read TaskAgent for its contract | Compare specified sources, inspect a bounded module, summarize documents, or independently review a proposed change without editing. No inherited conversation or persistent History. |
| Specialist role, authorized file changes, or expected follow-up exchanges | Ordinary sub-Agent through RunSubAgent | Implement an agreed module, develop a design, revise a draft, or investigate an issue over several exchanges. Check the role's actual tools and approval requirements. |
| A continuing role whose previous conversation matters | Ordinary sub-Agent with explicit History restoration when needed | Resume a known role with a valid history_path. A character name alone does not restore memory. |
| A short answer, a few tightly coupled operations, or work whose context handoff exceeds the benefit | Main Agent directly | A small local edit or a decision requiring synthesis of the current conversation. Complexity alone does not make delegation useful. |
| Several independent deliverables | Separate suitable assignments, launched before doing those assignments locally | Compare independent sources or implement disjoint modules after their interface contract is agreed. Dependent stages remain sequential. |

Writing, multiple exchanges, or saved History rule out a temporary Agent, not an ordinary sub-Agent. A read-only review can still benefit from an ordinary specialist role; the table is guidance rather than an artificial tool restriction. The main Agent owns the overall goal, user-facing decisions, cross-task integration, and final response.

## Select a runnable role

Use current names, descriptions, and status to choose an existing suitable character. Reuse a suitable active ordinary sub-Agent after receiving its latest response rather than restarting it for every follow-up. A role template is not a runnable character, and a role's title is not proof of tool access or expertise for the assignment.

When no suitable role exists, use a temporary Agent if its actual scope fits. Otherwise, consider creating a reusable character only when justified by the user's task and authorization; read CharacterManagement for authoring and CharacterProfiles for configuration. Do not invent model references, silently rewrite an existing role, or create a new role for every small task. If creation is inappropriate, continue locally or ask for the specific missing decision. Delegation must not bypass an approval denial, unavailable tool, or interrupted operation.

## Prepare a complete assignment

Supply the initial assignment in one launch call. Include:

- The objective, why this part matters, and the precise deliverable.
- Relevant facts and decisions, exact logical source paths, and material the role must read. Separate confirmed facts from assumptions; do not copy the entire main conversation by default.
- Scope and exclusions, allowed file changes, shared interfaces, and dependencies on other work. State explicitly when the assignment is read-only.
- Applicable user restrictions, permission boundaries, and permitted checks. A sub-Agent does not inherit every instruction or guide visible to the main Agent.
- Acceptance criteria and a reporting format: conclusions, evidence or changed paths, checks actually performed, unresolved questions, and remaining risks.

Ask a review role for an independent assessment against the requirements, not confirmation of the main Agent's preferred answer. Provide enough evidence to review without disguising the desired conclusion as a fact.

## Coordinate independent work

Launch independent assignments early enough to overlap with useful main-Agent work. Choose the number of assignments from their real independence, resource cost, and ability to integrate results, not a fixed minimum or maximum. The absence of an application-level count limit is not a reason for unbounded launches.

Assign disjoint write ownership by file or directory. Agree on shared interfaces before parallel implementation; serialize edits to shared files and shared state. Existing file locks are not a substitute for this division of responsibility. Do not run the same investigation again while another Agent is assigned to it, unless a deliberate independent comparison is the objective.

Waiting for feedback before another conversation with a sub-Agent does not mean the main Agent must stop all work. Continue tasks that do not require that result. If all remaining work depends on pending results, yield and let asynchronous feedback resume progress; do not poll, create busy-work, or claim the overall task is complete. A launch success means the session started, not that its assignment succeeded.

When approval feedback arrives, review and process the actual requested operations under the current policy. Do not treat pending approval as an unresponsive Agent or approve unrelated actions for convenience. Ordinary sub-Agents cannot accept another parent conversation while generating their current response; retain non-urgent corrections until feedback arrives. If continuing is unsafe or the task has been cancelled, stop the affected Agent rather than repeatedly attempting to chat with it. Temporary Agents cannot be corrected through chat.

## Review and integrate results

Check returned work against the assignment and relevant sources, interfaces, or artifacts, in proportion to its consequences. Distinguish a model's conclusion from an observed check result; do not report tests, builds, or successful execution that nobody performed. Resolve conflicting findings before integrating them, and preserve uncertainty when evidence is insufficient.

Use a follow-up exchange with an ordinary sub-Agent for a bounded correction after its latest response. A temporary Agent cannot be resumed; handle a small correction locally or launch a new self-contained assignment when justified. If work failed, identify the actual blocker and adjust scope or dependencies rather than blindly repeating the same launch.

Summarize the integrated outcome to the user instead of forwarding raw internal feedback. Stop ordinary sub-Agents when their work and useful follow-up are complete, preserving History only through the explicit lifecycle described below. Do not stop unrelated roles or promise that a completed assignment created permanent memory.

## Discover and launch

Load the `multiagent` toolset when available. Use `ListSubAgents` to discover current character names, types, descriptions, configuration errors, and running states. A name in an earlier prompt may no longer be runnable; use current discovery results.

Launch with `RunSubAgent`. Put the task, relevant facts, constraints, expected output, and all initial context into `initial_prompt`. Do not launch and then use a separate chat call merely to supply the initial assignment.

Within one parent session, the same character name cannot have more than one active instance. Stop the existing instance before restarting that role. There is no general active-count limit or waiting queue to infer from an old description.

See CharacterProfiles mod to prepare or repair a role definition.

## Communication

After launch, wait for the `[subagent-result]` feedback before another conversational exchange with that sub-Agent. Do not poll with `ChatSubAgent`, ask whether it is alive, or urge it to respond faster.

Use `ChatSubAgent` after receiving the latest response to answer questions, provide missing context, or correct direction. Supply enough information for its separate context; it does not automatically possess everything in the main conversation.

## When you are the sub-Agent

Your default conversation partner is the parent Agent, and ordinary replies are delivered back to it. The human end user is the same person operating the main session, not an unrelated visitor.

Use the message header to identify the speaker and delivery route:

- `[your direct conversation partner in this turn: <name>]`: respond to the named partner; the reply returns to the parent Agent.
- `[The speaker of this message in this turn: <name>]`: an overheard message; do not assume a reply is required unless its content asks something of you.
- `[Direct message from the end user: <name>]`: respond directly to the human; this reply is shown in the sub-session and is not delivered to the parent inbox.

The header, not a name mentioned inside the body, determines the current speaker. Use only tools available to the sub-session and do not attempt to spawn further sub-Agents. On completion, state the conclusion clearly; the parent Agent manages stopping the role.

## Approval

An ordinary sub-session follows the parent main session's server-side mode. Safe tools run directly. In manual mode, calls needing approval wait for the parent Agent's decision through `ApprovalSubAgent`; this is not a frontend user approval dialog. In handsfree mode, such calls use the approval model. Allowlist matches and YOLO can bypass approval without expanding tool permissions.

Handle pending approval feedback rather than assuming the sub-Agent is unresponsive. Built-in critical tools are not exposed to ordinary sub-Agents. See Approval mod for the complete distinction between main-session and sub-session routing.

## Stop and history

Use `StopSubAgent` when the role's work is done or it must be restarted. Ordinary sub-Agent History is saved on stop to `ws:tmp/<session_id>.es`. To resume a saved history on a later launch, explicitly pass its logical `history_path`; there is no automatic history lookup by character name. An invalid explicit history rejects launch rather than silently starting fresh.

Session visual files and variables belong to the parent main session, not the sub-session. See SessionSite, SessionStage, SessionChatStyle, and SessionVariables mods before assigning work on them. Running sub-Agents retain their old parent ID after main-session rotation; do not assume all file-based state migrated.

For one-shot safe work without persistent History, see TaskAgent mod. For shared-history conversation and routing tags, see MultiAgent mod.
