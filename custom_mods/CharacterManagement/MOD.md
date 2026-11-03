# Character Management

Use this guide to create, update, and organize character profiles, write role prompts, and select reusable templates. CharacterProfiles is the authoritative guide to profile layout, metadata, model references, and discovery errors; this guide adds the authoring workflow.

A `task` character is an ordinary character with a task-focused prompt, not a temporary Agent. Ordinary characters can explicitly resume saved History. Temporary Agents have a different lifecycle and do not save History; see TaskAgent when that is the intended execution model.

## Tools and authority

Reading this mod supplies instructions only. It does not create a character, load toolsets, start an Agent, or grant permissions.

- Load the `filesystem` toolset when permitted before using file tools to inspect, copy, or edit profiles and templates.
- Load the `multiagent` toolset when available before using `ListSubAgents`, `RunSubAgent`, or `StopSubAgent`.
- Discovery and launch tools are for main Agents with the corresponding tool availability. An ordinary sub-Agent or temporary Agent must not infer permission to create further sub-Agents from this guide.
- Templates guide the work of project Agent roles. Follow the actual assignment using the tools available to the role and the runtime approval process; a role prompt does not expand tool permissions.

## Create a character

1. Determine whether the role belongs in `ws:characters/roleplay/<name>` or `ws:characters/task/<name>`.
2. Inspect both categories for name conflicts and inspect any existing target files. Names are globally unique across the two categories. Preserve unrelated characters; do not overwrite an existing profile without explicit intent.
3. Select the name of an existing, usable LLM Profile. Use the user's confirmed selection or an already known valid name. If the choice is unknown, ask the user to select or confirm it in the model configuration Tab. Do not invent a Profile, duplicate its configuration, or read or display credentials merely to obtain a name.
4. Write the role prompt using the rules below, or read and adapt one selected template.
5. Create `profile.md` and its sibling `profile.md.meta`. There is no registration step. A copied prompt alone is not a complete character.
6. Inspect the next `ListSubAgents` result and resolve configuration errors before reporting that the role is runnable.
7. Start the role only if the user's actual task calls for execution. A request to create a character alone does not authorize a model run. Read SubAgent before launching or managing its conversation.

All file-tool paths must be complete sandbox logical paths. Use `/` between path components, without a trailing slash in tool arguments. Do not use bare paths, physical absolute paths, or parent traversal.

### Minimal complete file pair

The following is an illustrative new task character. Use it only after confirming that the name `BackendDeveloper` is unused and that `coding-model` is an existing Profile selected for this role; substitute the actual confirmed name otherwise.

File: `ws:characters/task/BackendDeveloper/profile.md`

```markdown
# BackendDeveloper

You are a backend development specialist. Turn agreed interface contracts and data models into maintainable server-side implementations.

## Input Check
Confirm the interface contract, data model, business rules, technology stack, and project restrictions. Identify missing or contradictory inputs before changing files.

## Workflow
Follow the agreed architecture, implement the requested behavior and failure paths, and keep changes within scope.

## Deliverables
Report the files changed, the implemented behavior, checks actually performed, and unresolved risks. Distinguish unverified behavior from verified results.

## Acceptance Criteria
The implementation follows the agreed contract, handles its specified errors, and preserves unrelated behavior. Verify it against the assignment's acceptance criteria, report the checks actually performed, and identify any behavior that remains unverified.

## Boundaries
Do not redesign the architecture, change the agreed data model, expose credentials, or expand the task without approval.
```

File: `ws:characters/task/BackendDeveloper/profile.md.meta`

```text
[llm_profile]
coding-model

[description]
Implement backend behavior from agreed contracts and data models.
```

`[llm_profile]` is required. `[description]` is optional discovery text, not the role's full system prompt. `[profile]` may list additional readable logical file paths, one per line, loaded in declaration order as separate system messages after `profile.md`. `[avatar]` optionally declares an avatar file path; read CharacterAvatars before configuring it.

Keep unrelated metadata sections when editing a field. The character directory stores a Profile name reference, not `base_url`, `api_key`, or copied model settings. Missing metadata, an unavailable model reference, conflicting names, or invalid additional prompt paths leave an error visible in discovery and prevent launch; see CharacterProfiles for the complete format.

## Write the role prompt

### Roleplay characters

Use second-person language throughout, describing the character as a person:

- Appearance and clothing.
- Personality, motivations, and relationships.
- Speech patterns and interaction style.
- Knowledge and its limits.
- Behavioral boundaries, including any conventions for actions and inner thoughts.

Keep infrastructure out of the characterization. Do not describe registration, sub-Agent machinery, or tool-based launching inside the persona.

### Task characters

Use second-person language and make the division of work explicit:

- Expertise and responsibilities.
- Required inputs and how to handle missing or contradictory information.
- The working procedure.
- Output format and expected deliverables.
- Acceptance criteria and how to report checks actually performed.
- Boundaries: what this role does not do and when to ask the parent Agent for a decision.

Avoid repeating runtime guarantees as invented prompt mechanisms. A professional template defines a working procedure, not additional tools, file access, or an alternative approval policy.

## Select and use templates

The read-only library contains **45 professional role templates across 16 domains** under `custom_mods:CharacterManagement/templates/subagent-templates`.

First read `custom_mods:CharacterManagement/templates/subagent-templates/README.md`, then read only the selected files using their exact indexed names. For example, the backend implementation prompt is `custom_mods:CharacterManagement/templates/subagent-templates/Backend/03-BackendDeveloper.md`. Loading this mod does not load the template bodies. Do not load the whole library or treat individual template files as separate mods.

| Domain | Roles |
|---|---|
| AI | AIArchitect, PromptEngineer, MachineLearningEngineer |
| AV | Director, Producer |
| Backend | BackendArchitect, DatabaseDesigner, BackendDeveloper, Auditor |
| Data | DataEngineer, DataAnalyst, DataViz |
| Design | Brander, VisualDesigner, Presenter |
| DevOps | DevOps, SRE |
| Finance | MacroAnalyst, IndustryResearcher, RiskManager |
| Frontend | Aesthetic, InteractionDesigner, FrontendArchitect, FrontendDeveloper |
| Games | GameDesigner, GameDeveloper |
| General | ProjectManager, CodeReviewer, Localizer, Documentarian |
| Legal | LegalResearcher, ContractReviewer |
| Marketing | MarketAnalyst, Marketer, Copywriter |
| Mobile | MobileDesigner, MobileDeveloper |
| Product | ProductManager, UserResearcher |
| Research | LiteratureReviewer, Experimentalist, Academic |
| Writing | Curator, Writer, Editor |

Two styles are available:

- **Grill Me interrogation:** planning, design, architecture, and research roles turn ambiguity into explicit decisions through staged questions. The owner is the parent Agent or the actual decision-maker, not an invented end user. Adapt a fully automated assignment to state assumptions instead of pretending an answer was received.
- **Execution:** implementation, writing, translation, and production roles turn agreed inputs into deliverables using an input check, workflow, output standard, acceptance checklist, and explicit boundaries.

### Copy or adapt one prompt

After inspecting the source and confirming that the destination is new or an explicitly authorized replacement, use `Copy` from the selected `custom_mods:` file to the exact `ws:characters/task/<name>/profile.md` file. Alternatively, use `Read` followed by `Write` to adapt the prompt to the assignment. Preserve its responsibilities and boundaries.

The source is read-only through standard file tools. Do not use `Move`, edit the original template, or bypass the restriction with Shell. Do not copy the entire library into a character directory. File copying can overwrite an existing destination, so check before copying; do not delete an existing role merely to make the copy succeed.

After copying, write the separate `profile.md.meta` with a confirmed LLM Profile name and an appropriate description. Copying a Markdown prompt does not configure its model or make it runnable by itself.

### Reuse an additional prompt

Instead of copying a template into `profile.md`, a role can keep its own primary prompt and reference a readable library file in `[profile]`. For example, an additional path can be `custom_mods:CharacterManagement/templates/subagent-templates/Backend/03-BackendDeveloper.md`.

This is a separate system message, not an include expanded into `profile.md`, and it does not copy model settings. Choose one placement for a given template; do not both copy the full template into the primary prompt and list it again as an additional prompt. To customize shared content, copy it to an authorized `ws:` location and edit that copy, then reference the copy if needed.

### Suggested pipelines

Pass explicit deliverables between roles; do not assume that roles have the parent conversation or automatically share context.

- **Software engineering:** ProductManager → InteractionDesigner → Aesthetic → FrontendArchitect / BackendArchitect → DatabaseDesigner → FrontendDeveloper / BackendDeveloper → CodeReviewer → Auditor → DevOps → SRE.
- **Content creation:** Curator → Writer → Editor.
- **Data analysis:** DataEngineer → DataAnalyst → DataViz.
- **Research:** LiteratureReviewer → Experimentalist → Academic.

## Inspect and update

`ListSubAgents` returns an `agents` array. Check `name`, `type`, `profile_path`, `description`, `llm_profile_name`, `profile_available`, `error`, and `session`. A listed name is not proof of a runnable character. Confirm `profile_available=true` and `error=null` before launch. The list intentionally excludes full model configuration and API keys; do not read credentials to compensate for that design.

Edit `profile.md` for the primary prompt, `[profile]` for additional prompts and their order, `[llm_profile]` for the model reference, and `[description]` for discovery text. Preserve other sections and avoid creating name conflicts by renaming directories.

Changes affect later discovery and new launches. They do not rewrite the context of an already running sub-Agent or an existing multi-Agent participant snapshot. If the assignment requires restarting an instance, let the main Agent decide when to stop and restart it through the SubAgent workflow; do not do so automatically merely because a file changed.

## Launch and History boundary

Read SubAgent when the task requires a launch, communication, approval, stopping, or History restoration. `RunSubAgent` requires `name`, `initial_prompt`, `user_name`, and `message_type`; use the actual sender identity, and put the complete initial assignment in `initial_prompt`.

Without `history_path`, an ordinary sub-Agent starts with empty History. Stopping ordinarily returns temporary History at `ws:tmp/<session_id>.es`; retaining it in a character directory is an explicit file-management choice, and a later launch must still provide its logical `history_path`. Merely placing an `.es` file in the character directory does not enable automatic restoration. Temporary Agents do not save History.

For shared-history participation, read MultiAgent. For avatars, read CharacterAvatars. These are optional follow-on guides, not additional automatic dependencies of this authoring workflow.
