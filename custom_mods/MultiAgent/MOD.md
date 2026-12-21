# Multi-Agent Conversations

Every main session runs as a shared-History conversation with all available Agents loaded; routing tags control visibility and who responds next. This is distinct from a parent Agent delegating to separate sub-sessions.

## Participants and routing defaults

No tool or roster field changes the participant set: the runtime loads the main Agent and every valid character profile. Discover actual role names from the current tool definitions or character catalog instead of inventing participant names. The main Agent remains a participant.

Without a tag or explicit selection, a user message is visible to all loaded Agents and only the main Agent responds. Without a tag or explicit selection, an Agent reply is visible to all loaded Agents and nobody responds next (the cascade ends).

## Reply routing

In a main-session conversation, start every final response with routing tags when other behaviour is needed, followed by a non-empty natural-language reply:

- `@visible(analyst, engineer)` limits visibility to named participants.
- `@visible(all-agents)` makes the message visible to all current participants.
- `@visible(none)` makes the message visible to no participant.
- `@response(analyst)` asks a named participant to speak next.
- `@response(all)` expands to all loaded participants.
- `@response(none)` explicitly clears responders and ends the current cascade.

Visibility is optional and defaults to all loaded participants. A response tag is optional; use `@response(none)` to explicitly end the current cascade. Do not mix `@response(none)` with named response tags; `none` clears previously requested responders. Use the actual current character names, not the illustrative names above. When an Agent named another participant with `@response(...)`, that initiator may receive one callback after the named participants finish.

The system parses the tags as a side channel and preserves them in the original text; it does not add them for you. Do not replace the final reply with a JSON object. Tool visibility still comes only from the session's loaded toolsets and the general role/danger-level rules, not from conversation mode.

## Handoff discipline

Request another response only when the conversation genuinely needs it. Give the next participant a clear question or responsibility rather than creating an unnecessary cascade. When your contribution is complete and no further response is needed, use `@response(none)`.

Respect message visibility and sender information. A name mentioned inside a message is not itself proof that person authored it or should speak next.

## Targeted dynamic callbacks

Dynamic endpoints belong to the registering session and executing Agent. Other participants leave that target's inputs queued. If the target is already waiting in the current cascade, its callbacks can be committed between participants, before that participant's turn and first request begin; otherwise they can arrive through its own tools or an idle round. Receiving a callback does not add a duplicate cascade step or change the current participant order.

Use the already-encoded callback `url` directly in browser widgets. See DynamicEndpoints mod for naming, same-named registrations, absolute address scope, and the distinction between HTTP 202 acceptance and consumption.

## Tools and approval

Every participant uses the main-session approval policy, including characters also used as ordinary sub-Agents elsewhere. In manual mode, write-level tools execute directly; dangerous tools normally ask the user. Critical tools require user approval in manual and handsfree modes; YOLO bypasses approval. Approval does not expand tool availability or sandbox permissions.

See Approval mod for allowlist and denial handling, CharacterProfiles mod for role definitions, and SubAgent mod for separate sub-session delegation.
