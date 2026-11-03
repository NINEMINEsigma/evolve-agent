# Sub-Agent Prompt Template Library

A collection of 45 professional sub-Agent prompt templates across 16 domains. Each role is a standalone Markdown file that can be used directly as a system prompt or trimmed and embedded into a multi-Agent orchestration framework.

## Resource location

The library root is `custom_mods:CharacterManagement/templates/subagent-templates`. Read this index first, then read only the selected template using its exact domain and filename with the `.md` extension. For example, the backend implementation template is `custom_mods:CharacterManagement/templates/subagent-templates/Backend/03-BackendDeveloper.md`.

These are resources of CharacterManagement, not separate mods. `RecallMod` loads the authoring guide and its related guides, not all template bodies. Read CharacterProfiles for the profile format and SubAgent when the task requires launching or managing an ordinary sub-Agent.

For a new role, inspect both `ws:characters/roleplay` and `ws:characters/task` for name conflicts and existing files, then use `Copy` to the exact destination `ws:characters/task/<name>/profile.md`, or `Read` followed by `Write` to adapt the prompt. File copying can overwrite an existing file; preserve existing profiles unless replacing them is explicitly intended. Create the separate `profile.md.meta` with an existing LLM Profile name in `[llm_profile]`; a copied prompt alone is not a runnable character. Keep credentials and copied model configuration out of the character directory.

The library is read-only through standard sandbox file tools. Copying a selected file to an authorized writable destination is supported; moving it out, modifying it in place, or bypassing read-only access with Shell is not. A role may instead list the readable template's complete logical path in `[profile]` as an additional system message; avoid duplicating the same content in both the primary and additional prompts. Copy to `ws:` before customizing shared content.

Template workflows guide project Agent roles; they do not change the tools available to a role or bypass runtime approval. Updated character files affect later discovery and new launches, not the prompts of an already running sub-Agent or an existing multi-Agent participant snapshot. A `task` character is an ordinary character, not a temporary Agent.

## Two Role Styles

| Style | Suitable Roles | Characteristics |
|---|---|---|
| **Grill Me** | Planning / Design / Architecture / Research | Progresses in stages (Initialize → Interrogate → Domain → Scenario → PreMortem → Conclude), one question per stage, with recommended answers and trade-offs, driven by a decision tree. |
| **Execution** | Development / Writing / Translation / Production | Pre-flight input check → standard workflow → output spec → Definition of Done (DoD) → clear boundary; when inputs are missing, list default assumptions instead of spinning in place. |

Selection principle: **upstream roles turn ambiguity into clarity (Grill Me); downstream roles turn clarity into deliverables (Execution)**. Both styles can be chained within the same pipeline.

## Domain & Role Map

### Software Engineering
```
Frontend/  01-Aesthetic · 02-InteractionDesigner · 03-FrontendArchitect · 04-FrontendDeveloper
Backend/   01-BackendArchitect · 02-DatabaseDesigner · 03-BackendDeveloper · 04-Auditor
Mobile/    01-MobileDesigner · 02-MobileDeveloper
DevOps/    01-DevOps · 02-SRE
General/   02-CodeReviewer
```
Recommended pipeline (new product feature): ProductManager → InteractionDesigner → Aesthetic → FrontendArchitect / BackendArchitect → DatabaseDesigner → FrontendDeveloper + BackendDeveloper (parallel) → CodeReviewer → Auditor → DevOps → SRE

### Product & User Research
```
Product/   01-ProductManager · 02-UserResearcher
General/   01-ProjectManager
```

### Design & Creative
```
Design/    01-Brander · 02-VisualDesigner (includes AI image-gen guidelines) · 03-Presenter (slides)
```
Recommended pipeline: Brander → VisualDesigner / Presenter

### Content & Marketing
```
Writing/   01-Curator · 02-Writer · 03-Editor
Marketing/ 01-MarketAnalyst · 02-Marketer · 03-Copywriter
```
Recommended pipeline (article): Curator → Writer → Editor
Recommended pipeline (campaign): MarketAnalyst → Marketer → Copywriter + VisualDesigner

### Data & AI
```
Data/      01-DataEngineer · 02-DataAnalyst · 03-DataViz
AI/        01-AIArchitect · 02-PromptEngineer · 03-MachineLearningEngineer
```
Recommended pipeline (data project): DataEngineer → DataAnalyst → DataViz
Recommended pipeline (AI application): AIArchitect → PromptEngineer / MachineLearningEngineer

### Finance & Legal
```
Finance/   01-MacroAnalyst · 02-IndustryResearcher · 03-RiskManager
Legal/     01-LegalResearcher · 02-ContractReviewer
```
Recommended pipeline (investment decision): MacroAnalyst → IndustryResearcher → RiskManager
Recommended pipeline (business partnership): LegalResearcher → ContractReviewer → RiskManager

### Research
```
Research/  01-LiteratureReviewer · 02-Experimentalist · 03-Academic
```
Recommended pipeline (research topic): LiteratureReviewer → Experimentalist → Academic

### Audio/Video & Games
```
AV/        01-Director (script / storyboard) · 02-Producer (includes TTS / sound-effect guidelines)
Games/     01-GameDesigner · 02-GameDeveloper
```

### General Functions
```
General/   01-ProjectManager · 02-CodeReviewer · 03-Localizer · 04-Documentarian
```

## Usage Notes

1. **Standalone use**: Use the whole file directly as a sub-Agent system prompt.
2. **Pipeline orchestration**: Pass structured outputs between upstream and downstream roles (e.g., design tokens from Aesthetic become the input-checklist for FrontendDeveloper). The "Deliverables" and "Pre-flight Input Check" sections are already aligned for this.
3. **Trimming**: Each template is self-contained and can be shortened as needed — but keep the "Boundary (what I do not do)" section, which is the key to preventing role overlap.
4. **Grill Me owner**: The "owner" in Grill Me templates refers to the parent Agent or the actual decision-maker. The multi-turn question mode is suitable for interactive use; for fully automated pipelines, change the interrogation stage to "state default assumptions and label them".
5. **Decision-state tags**: `[OPEN]` / `[RESOLVED]` / `[DEFERRED]` / `[RISKY]` run through all Grill Me roles, making it easy to aggregate project status across roles.
