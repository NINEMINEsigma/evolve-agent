import type { LlmProfile, ModalityType, DynamicSandboxSpaceWithAvailability } from "@origin/types";
import { isJsonObject, isStringMap } from "@origin/utils/jsonValue";
import { DEFAULT_SOUL_FILE, isSoulFileName } from "@origin/constants/llmProfile";
import type { PreviewRuntime } from "../types";
import { createCharacterProfiles, createCharacterAvatars } from "../data/catalog";
import { PREVIEW, MCP_CONFIG_PATH } from "../constants";
import { PreviewHttpError, PreviewValidationError, flag, integer, jsonResponse, objectBody, readBody, text } from "./contracts";
import labels from "../content/zh-CN.json";

function profileInput(value: unknown, location: readonly (string | number)[] = ["body"]): LlmProfile {
  const body = objectBody(value, location);
  const field = (name: string) => text(body[name], [...location, name]);
  const nullable = (name: string) => body[name] === null ? null : field(name);
  if (!isStringMap(body.default_headers)) throw new PreviewValidationError([
    { loc: [...location, "default_headers"], msg: "Expected string header values", type: "value_error" },
  ]);
  if (!isJsonObject(body.client_kwargs)) throw new PreviewValidationError([
    { loc: [...location, "client_kwargs"], msg: "Expected a JSON object", type: "value_error" },
  ]);
  if (typeof body.temperature !== "number" || !Number.isFinite(body.temperature)) throw new PreviewValidationError([{ loc: [...location, "temperature"], msg: "Invalid temperature", type: "float_type" }]);
  return {
    name: field("name"), llm_client_name: field("llm_client_name"), base_url: field("base_url"),
    model: field("model"), api_key: field("api_key"), temperature: body.temperature,
    default_headers: structuredClone(body.default_headers), client_kwargs: structuredClone(body.client_kwargs),
    max_output_tokens: integer(body.max_output_tokens, 1, [...location, "max_output_tokens"]), max_context_tokens: integer(body.max_context_tokens, 1, [...location, "max_context_tokens"]),
    reasoning_effort: field("reasoning_effort"), soul_file: field("soul_file"),
    force_read_media_as_user: flag(body.force_read_media_as_user, [...location, "force_read_media_as_user"]),
    vision_image_profile: nullable("vision_image_profile"), audio_profile: nullable("audio_profile"), vision_video_profile: nullable("vision_video_profile"),
  };
}
function sandboxInput(value: unknown): DynamicSandboxSpaceWithAvailability {
  const body = objectBody(value);
  const name = text(body.name, ["body", "name"]);
  const path = text(body.path, ["body", "path"]);
  const description = text(body.description, ["body", "description"]);
  const isReadonly = flag(body.is_readonly, ["body", "is_readonly"]);
  if (!/^[a-zA-Z][a-zA-Z0-9_-]*$/.test(name)) throw new PreviewHttpError(400, "sandbox_input_invalid", "Invalid namespace name");
  return { name, path, description, is_readonly: isReadonly, available: true };
}
export async function handleConfigRequest(request: Request, runtime: PreviewRuntime): Promise<Response | null> {
  const url = new URL(request.url), path = url.pathname, method = request.method;
  const store = runtime.store;
  const listSoulFiles = () => [...store.files.values()]
    .filter((file) => file.kind === "file" && isSoulFileName(file.path))
    .map((file) => file.path)
    .sort((a, b) => Number(b === DEFAULT_SOUL_FILE) - Number(a === DEFAULT_SOUL_FILE) || a.localeCompare(b));
  if (path === "/api/llm/soul-files" && method === "GET") {
    const response = jsonResponse({ files: listSoulFiles() });
    response.headers.set("Cache-Control", "no-store");
    return response;
  }
  if (path === "/api/mcp/config-location" && method === "GET") {
    const response = jsonResponse({ path: MCP_CONFIG_PATH });
    response.headers.set("Cache-Control", "no-store");
    return response;
  }
  if (path === "/api/llm/profiles") {
    if (method === "GET") return jsonResponse({ profiles: store.profiles });
    const body = await readBody(request);
    if (method === "POST" || method === "PUT") {
      const profile = profileInput(method === "POST" ? body : body.profile, method === "POST" ? ["body"] : ["body", "profile"]);
      const original = method === "PUT" ? text(body.profile_name, ["body", "profile_name"]) : null;
      if (!profile.name.trim()) throw new PreviewValidationError([{ loc: method === "POST" ? ["body", "name"] : ["body", "profile", "name"], msg: "Profile name cannot be blank", type: "value_error" }]);
      if (original && !store.profiles.some((item) => item.name === original)) throw new PreviewHttpError(404, "profile_not_found", "Profile does not exist");
      if (store.profiles.some((item) => item.name === profile.name && item.name !== original)) throw new PreviewHttpError(409, "profile_conflict", "Profile name is already used");
      if (!listSoulFiles().includes(profile.soul_file)) throw new PreviewHttpError(409, "profile_conflict", "Select an existing SOUL.md or SOUL_<name>.md file in the agentspace root");
      const exists = (name: string | null) => name === null || name === profile.name || store.profiles.some((item) => item.name === name);
      if (![profile.vision_image_profile, profile.audio_profile, profile.vision_video_profile].every(exists)) throw new PreviewHttpError(409, "profile_conflict", "Unknown referenced profile");
      store.profiles = store.profiles.filter((item) => item.name !== original);
      store.profiles.push(profile);
      if (original && original !== profile.name) {
        for (const item of store.profiles) {
          if (item.vision_image_profile === original) item.vision_image_profile = profile.name;
          if (item.audio_profile === original) item.audio_profile = profile.name;
          if (item.vision_video_profile === original) item.vision_video_profile = profile.name;
        }
        for (const key of ["approval", "metadata", "toolchain", "image", "audio", "video"] as const) if (store.references[key] === original) store.references[key] = profile.name;
        for (const session of store.sessions.values()) if (session.profileName === original) session.profileName = profile.name;
      }
      runtime.events.broadcast({ type: "llm_profile_changed", ...(original && original !== profile.name ? { operation: "renamed" as const, old_name: original, new_name: profile.name } : {}) });
      return jsonResponse({ profile, notification_failures: [] });
    }
    if (method === "DELETE") {
      const name = text(body.profile_name, ["body", "profile_name"]), replacement = body.replacement_profile_name === null ? null : text(body.replacement_profile_name, ["body", "replacement_profile_name"]);
      if (!store.profiles.some((item) => item.name === name)) throw new PreviewHttpError(404, "profile_not_found", "Profile does not exist");
      if (replacement === name || (replacement !== null && !store.profiles.some((item) => item.name === replacement))) throw new PreviewHttpError(409, "profile_conflict", "Invalid replacement profile");
      const incoming = store.profiles.some((item) => item.name !== name && [item.vision_image_profile, item.audio_profile, item.vision_video_profile].includes(name));
      if (incoming && replacement === null) throw new PreviewHttpError(409, "profile_conflict", "Choose a replacement for referenced profile");
      const switched: string[] = [];
      for (const session of store.sessions.values()) if (session.profileName === name) { session.profileName = replacement ?? ""; switched.push(session.info.id); }
      store.profiles = store.profiles.filter((item) => item.name !== name);
      for (const profile of store.profiles) {
        if (profile.vision_image_profile === name) profile.vision_image_profile = replacement;
        if (profile.audio_profile === name) profile.audio_profile = replacement;
        if (profile.vision_video_profile === name) profile.vision_video_profile = replacement;
      }
      for (const key of ["approval", "metadata", "toolchain", "image", "audio", "video"] as const) if (store.references[key] === name) store.references[key] = replacement;
      runtime.events.broadcast({ type: "llm_profile_changed", operation: "deleted", old_name: name, new_name: replacement });
      return jsonResponse({ deleted: true, profile_name: name, replacement_profile_name: replacement, switched_sessions: switched, pending_sessions: [], notification_failures: [] });
    }
    return null;
  }
  if (path === "/api/llm/clients" && method === "GET") return jsonResponse({ clients: ["anthropic_client", "lmstudio_client", "openai_client", "responses_client"] });
  const reference = path === "/api/approval/profile" ? "approval" : path === "/api/metadata/profile" ? "metadata" : path === "/api/toolchain-summary/profile" ? "toolchain" : null;
  if (reference) {
    if (method === "GET") return jsonResponse(store.profileState(store.references[reference]));
    if (method === "PUT") {
      const body = await readBody(request), name = body.profile_name === null ? null : text(body.profile_name, ["body", "profile_name"]);
      if (name !== null && !store.profiles.some((item) => item.name === name)) throw new PreviewHttpError(404, "profile_not_found", "Unknown profile");
      const profile = store.profiles.find((item) => item.name === name);
      if (reference === "approval" && profile) {
        const missing = ["llm_client_name", "base_url", "model"].filter((key) => {
          switch (key) {
            case "llm_client_name": return !profile.llm_client_name.trim();
            case "base_url": return !profile.base_url.trim();
            case "model": return !profile.model.trim();
            default: throw new Error("Unexpected profile field");
          }
        });
        if (missing.length) throw new PreviewHttpError(409, "profile_conflict", "Approval profile lacks connection fields", { profile_name: name, missing_fields: missing });
      }
      store.references[reference] = name;
      const state = store.profileState(name);
      if (reference === "approval") runtime.events.broadcast({ type: "approval_profile_changed", approval_profile_name: name, approval_profile_model: state.model, approval_profile_available: state.available });
      if (reference === "metadata") runtime.events.broadcast({ type: "metadata_profile_changed", metadata_profile_name: name, metadata_profile_model: state.model, metadata_profile_available: state.available });
      if (reference === "toolchain") runtime.events.broadcast({ type: "toolchain_summary_profile_changed", toolchain_summary_profile_name: name, toolchain_summary_profile_model: state.model, toolchain_summary_profile_available: state.available });
      return jsonResponse({ state });
    }
  }
  if (path === "/api/modality/profiles") {
    if (method === "GET") return jsonResponse({ image: store.profileState(store.references.image), audio: store.profileState(store.references.audio), video: store.profileState(store.references.video) });
    if (method === "PUT") {
      const body = await readBody(request);
      if (body.media_type !== "image" && body.media_type !== "audio" && body.media_type !== "video") throw new PreviewValidationError([{ loc: ["body", "media_type"], msg: "Unknown modality", type: "literal_error" }]);
      const key: ModalityType = body.media_type;
      const name = body.profile_name === null ? null : text(body.profile_name, ["body", "profile_name"]);
      if (name !== null && !store.profiles.some((item) => item.name === name)) throw new PreviewHttpError(404, "profile_not_found", "Unknown profile");
      store.references[key] = name;
      const image = store.profileState(store.references.image), audio = store.profileState(store.references.audio), video = store.profileState(store.references.video);
      runtime.events.broadcast({ type: "modality_profile_changed", modality_vision_image_profile_name: image.profile_name, modality_vision_image_profile_model: image.model, modality_vision_image_profile_available: image.available,
        modality_audio_profile_name: audio.profile_name, modality_audio_profile_model: audio.model, modality_audio_profile_available: audio.available,
        modality_vision_video_profile_name: video.profile_name, modality_vision_video_profile_model: video.model, modality_vision_video_profile_available: video.available });
      return jsonResponse({ state: store.profileState(name) });
    }
  }
  if (path === "/api/agent-loop/settings" && (method === "GET" || method === "PUT")) {
    if (method === "PUT") {
      const body = await readBody(request);
      const extra = Object.keys(body).find((key) => key !== "max_tool_turns");
      if (extra) throw new PreviewValidationError([{ loc: ["body", extra], msg: "Extra inputs are not permitted", type: "extra_forbidden" }]);
      const value = body.max_tool_turns;
      const turns = value === null ? null : integer(value, 1, ["body", "max_tool_turns"]);
      if (turns !== null && turns > Number.MAX_SAFE_INTEGER) throw new PreviewValidationError([{ loc: ["body", "max_tool_turns"], msg: "Tool turns exceed the upper limit", type: "less_than_equal" }]);
      store.maxToolTurns = turns;
    }
    return jsonResponse({ max_tool_turns: store.maxToolTurns, effective_max_tool_turns: store.maxToolTurns ?? PREVIEW.defaultMaxTurns, default_max_tool_turns: PREVIEW.defaultMaxTurns });
  }
  if (path === "/api/characters/profiles" && method === "GET") return jsonResponse(createCharacterProfiles());
  if (path === "/api/characters/avatars" && method === "GET") {
    const sessionId = text(url.searchParams.get("session_id"), ["query", "session_id"]);
    const session = store.session(sessionId);
    const soulFile = store.profiles.find((profile) => profile.name === session.profileName)?.soul_file || DEFAULT_SOUL_FILE;
    const payload = createCharacterAvatars(sessionId, soulFile, session.revision + 1);
    runtime.events.broadcast({ type: "system", session_id: sessionId, content: JSON.stringify({ main_agent_identity: payload.identity }) });
    return jsonResponse(payload);
  }
  if (path === "/api/skills/list" && method === "GET") return jsonResponse({ skills: [{ name: "research", description: labels.script.summary }, { name: "frontend", description: labels.script.title }] });
  if (path === "/api/sandbox-spaces/pick-directory" && method === "POST") return jsonResponse({ selected: true, path: "D:\\Projects\\demo" });
  if (path === "/api/sandbox-spaces") {
    if (method === "GET") return jsonResponse({ spaces: store.spaces });
    if (method === "POST") {
      const space = sandboxInput(await readBody(request));
      if (store.spaces.some((item) => item.name === space.name)) throw new PreviewHttpError(409, "sandbox_space_conflict", "Namespace already exists");
      store.spaces.push(space); return jsonResponse({ space });
    }
  }
  const spacePath = path.match(/^\/api\/sandbox-spaces\/([^/]+)$/);
  if (spacePath) {
    const name = decodeURIComponent(spacePath[1]), existing = store.spaces.find((item) => item.name === name);
    if (!existing) throw new PreviewHttpError(404, "sandbox_space_not_found", "Namespace does not exist");
    if (method === "DELETE") { store.spaces = store.spaces.filter((item) => item !== existing); return jsonResponse({ removed: true }); }
    if (method === "PUT") {
      const space = sandboxInput(await readBody(request));
      if (name !== space.name) throw new PreviewHttpError(400, "sandbox_space_name_mismatch", "Namespace cannot be renamed");
      store.spaces = store.spaces.map((item) => item === existing ? space : item); return jsonResponse({ space });
    }
  }
  return null;
}
