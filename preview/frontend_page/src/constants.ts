export const PREVIEW = {
  storagePrefix: "evolve_preview_v1:",
  timestamp: "2026-10-27T02:30:00.000+00:00",
  epochMs: 1793068200000,
  defaultProfile: "Evolve · Main",
  mainSession: "preview-main",
  emptySession: "preview-empty",
  multiSession: "preview-multi",
  archivedSession: "preview-archived",
  approvalSession: "preview-approval",
  questionSession: "preview-question",
  prepareTimeoutMs: 10000,
  chunkDelayMs: 45,
  subagentReplyDelayMs: 800,
  chunkChars: 14,
  maxFaults: 20,
  defaultMaxTurns: 90,
  cascadeDepth: 3,
  version: "preview-v1",
} as const;

export const PREVIEW_MAIN_AGENT = "main-agent";
export const MAIN_SESSION_AGENTS = [PREVIEW_MAIN_AGENT, "Research", "Design", "Editor"] as const;
export const DEFAULT_LOADED_TOOLSETS = ["filesystem", "core", "progress", "shell"] as const;
export const COLLOQUY_LOADED_TOOLSETS = [
  "filesystem", "core", "progress", "lsp", "frontend", "code",
  "shell", "extools", "cron", "dynamic", "archive",
] as const;

export const DEMO_ASSETS = {
  cover: "/demo/cover.svg", diagram: "/demo/diagram.svg",
  site: "/demo/site/index.html", stage: "/demo/stage/index.html",
  chatStyle: "/demo/chat-style/index.css",
} as const;
export const PREVIEW_MEDIA_URLS = new Map<string, string>();

export const TAB_IDS = ["chat", "goals", "resources", "changes", "media", "variables", "subagents", "characters", "site", "llm", "mcp", "sandbox"] as const;

export const MCP_CONFIG_PATH = "mcp_config.json";

export const GOAL_PREVIEW_SESSION_IDS = {
  todos: "preview-goals-todos",
  long: "preview-goals-long",
  source: "preview-goals-source",
  deleted: "preview-goals-deleted",
} as const;
