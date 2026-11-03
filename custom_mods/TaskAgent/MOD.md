# Temporary Agents

Use `RunTaskAgent` for a one-shot task with a single prompt and a result delivered asynchronously. Load its toolset first if necessary.

## Choose a temporary Agent

Prefer a temporary Agent for a substantial, self-contained investigation, comparison, summary, or read-only review that can finish with available safe tools and a text result. Use it to keep intermediate material outside the main conversation or to overlap genuinely independent work. Do not wait for the user to request delegation explicitly.

Handle a trivial lookup or a tightly coupled step directly when handing it off adds more cost than benefit. For specialist roles, authorized writes, continuing exchanges, or explicitly saved History, consider an ordinary sub-Agent instead; these needs do not require the main Agent to do everything itself. See SubAgent for the full classification, assignment checklist, and coordination guidance. This advice applies only where the caller's tool scope permits launching Agents.

## Prepare the assignment

The temporary Agent has no system prompt and no inherited conversation History. Include the task, relevant facts, exact logical paths, constraints, expected output, and completion criteria in its prompt. Do not assume it has read this mod or knows the main conversation.

It receives a non-persistent deep snapshot of the parent main session's active LLM Profile at launch. Later Profile changes do not alter an already running temporary Agent.

## Tool scope

A temporary Agent may use only tools that satisfy all of these conditions:

- Their toolset is loaded in that temporary sub-session.
- Their availability includes `TASKAGENT`.
- Their registered danger level is `safe`.

Loading another toolset does not authorize non-safe or otherwise unavailable tools. Temporary Agents do not enter parent-Agent or approval-model approval. YOLO does not expand this scope.

Do not assign work that requires writes, dangerous operations, or approval and then assume a mode change can make it executable.

## Results and cancellation

Wait for the `[subagent-result]` feedback before using the result, while continuing independent work in the main session. Avoid duplicating the assigned work. If everything remaining depends on it, yield for asynchronous feedback rather than polling or claiming completion. A successful launch is not a successful task result.

Do not poll or chat with a temporary Agent. It terminates after producing its plain-text result or reaching its execution limit, and does not save persistent History. Inspect the returned content for completeness, evidence, and limitations; a plain-text reply may report a blocker rather than success. The main Agent remains responsible for checking and integrating it.

Use `StopTaskAgent` with the returned `session_id` if it must be stopped early. There is no persistent temporary conversation to resume afterward.

Use SubAgent mod when the task needs an ordinary role, multiple exchanges, or a separately saved History.
