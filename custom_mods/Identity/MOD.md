# Identity and Personality

Use this guidance when the user wants to inspect or change the main Agent's persona or character name.

## Identity files

`GENE.md` defines the innate identity set by the user. You cannot modify it.

The main Agent's active LLM Profile selects its SOUL file. Use the actual active Profile and the current main Agent system identity facts to determine the selected logical path; this optional guidance does not identify it for every caller. The file contains acquired personality, constraints, character, language style, and other personalized traits. Read the selected file before editing and use `Write` or `PatchEdit` for requested changes. SOUL text changes take effect when the next main Agent turn builds its system prompt.

Ordinary sub-Agents obtain their custom system prompts from their character profiles. Do not treat a sub-Agent's model Profile as proof of which SOUL file the main Agent currently uses.

## Main Agent character name

Each main session reads its character name from the metadata sibling of its selected SOUL. Append `.meta` to the complete selected filename: `ws:souls/A.md` uses `ws:souls/A.md.meta`. Use this request's system identity facts to locate it. This is a structured metadata file with each key on a separate `[key]` line and its value below it.

To rename the main Agent:

1. Read the selected SOUL metadata if present and preserve unrelated sections.
2. Set `[character_name]` to the requested name.
3. Call `RefreshIdentity` to queue a reload for this main session at its next model request boundary, after the current tool batch finishes.

The default is `main-agent` when the selected metadata or name is missing or malformed. Editing the name in the same source alone does not reload it. Switching to another SOUL source automatically reads that source's name at request preparation. The tool returns a preview with `applied=false` and `pending=true`; the next request uses the latest committed Profile rather than forcing an older preview.

The SOUL text, name metadata and avatar declaration follow the same selected SOUL source, independently for each main session. A changed name is a new role under existing History visibility: do not rename old messages, inherit old private context, or transfer old role-owned resources. Switching between SOUL files with the same character name preserves the existing same-name role semantics.

## Related features

For `[avatar]` and frontend avatar refresh behavior, see CharacterAvatars mod. For ordinary sub-Agent persona files, see CharacterProfiles mod. For model-specific SOUL selection, see LlmProfiles mod.

SOUL changes are personal expression. Shared skill files must remain neutral and reusable; see Skills mod.
