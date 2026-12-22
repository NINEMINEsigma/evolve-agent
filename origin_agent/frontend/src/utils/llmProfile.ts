import type { LlmProfile } from "../types";
import type { LlmClientGroup, LlmProfileDraft, LlmProfileDraftValidation } from "../types/llmProfileUi";
import { LLM_NUMERIC_FIELDS, LLM_PROFILE_FIELDS, LLM_JSON_FIELDS } from "../constants/llmProfile";
import type { JsonObject } from "../types/jsonValue";
import { isJsonObject, isStringMap, sameJsonValue } from "./jsonValue";
import labels from "../constants/llmProfileMessages.json";

export function parseLlmDefaultHeaders(text: string): Record<string, string> {
  const value: unknown = text.trim() ? JSON.parse(text) : {};
  if (!isStringMap(value)) throw new TypeError(labels.headersObjectError);
  return value;
}

export function parseLlmClientKwargs(text: string): JsonObject {
  const value: unknown = text.trim() ? JSON.parse(text) : {};
  if (!isJsonObject(value)) throw new TypeError(labels.jsonObjectError);
  return value;
}

export function cloneLlmProfile(profile: LlmProfile): LlmProfile {
  return structuredClone(profile);
}

export function groupLlmProfiles(profiles: LlmProfile[], query: string): LlmClientGroup[] {
  const groups = new Map<string, Map<string, LlmProfile[]>>();
  const needle = query.trim().toLocaleLowerCase();
  for (const profile of profiles) {
    if (needle && ![profile.name, profile.model, profile.llm_client_name, profile.base_url]
      .some((value) => value.toLocaleLowerCase().includes(needle))) continue;
    let urls = groups.get(profile.llm_client_name);
    if (!urls) { urls = new Map(); groups.set(profile.llm_client_name, urls); }
    const entries = urls.get(profile.base_url) ?? [];
    entries.push(profile);
    urls.set(profile.base_url, entries);
  }
  return Array.from(groups, ([client, urls]) => ({
    client,
    baseUrls: Array.from(urls, ([baseUrl, entries]) => ({
      baseUrl, profiles: entries.slice().sort((a, b) => a.name.localeCompare(b.name)),
    })).sort((a, b) => a.baseUrl.localeCompare(b.baseUrl)),
  })).sort((a, b) => a.client.localeCompare(b.client));
}

export function createLlmProfileDraft(profile: LlmProfile): LlmProfileDraft {
  return {
    ...profile,
    default_headers: JSON.stringify(profile.default_headers, null, 2),
    client_kwargs: JSON.stringify(profile.client_kwargs, null, 2),
    reasoning_effort: profile.reasoning_effort || "none",
    temperature: String(profile.temperature),
    max_output_tokens: String(profile.max_output_tokens),
    max_context_tokens: String(profile.max_context_tokens),
  };
}

export function validateLlmProfileDraft(
  draft: LlmProfileDraft, profiles: LlmProfile[], originalName: string | null,
  soulFiles: readonly string[] | null,
): LlmProfileDraftValidation {
  const errors: LlmProfileDraftValidation["errors"] = {};
  const name = draft.name.trim();
  if (!name) errors.name = "请输入配置名称";
  else if (profiles.some((profile) => profile.name === name && profile.name !== originalName)) errors.name = "配置名称已存在";
  if (soulFiles === null) errors.soul_file = labels.soulFilesUnavailable;
  else if (soulFiles.length === 0) errors.soul_file = labels.soulFilesEmpty;
  else if (!soulFiles.includes(draft.soul_file)) errors.soul_file = labels.soulFileUnavailable;
  const numbers = { temperature: Number(draft.temperature), max_output_tokens: Number(draft.max_output_tokens), max_context_tokens: Number(draft.max_context_tokens) };
  for (const field of LLM_NUMERIC_FIELDS) {
    if (!draft[field].trim() || !Number.isFinite(numbers[field])) errors[field] = "请输入有效数字";
    else if (field !== "temperature" && !Number.isInteger(numbers[field])) errors[field] = "请输入整数";
  }
  let defaultHeaders: Record<string, string> = {};
  let clientKwargs: JsonObject = {};
  try {
    defaultHeaders = parseLlmDefaultHeaders(draft.default_headers);
  } catch (error) {
    if (!(error instanceof SyntaxError || error instanceof TypeError)) throw error;
    errors.default_headers = labels.headersObjectError;
  }
  try {
    clientKwargs = parseLlmClientKwargs(draft.client_kwargs);
  } catch (error) {
    if (!(error instanceof SyntaxError || error instanceof TypeError)) throw error;
    errors.client_kwargs = labels.jsonObjectError;
  }
  return { profile: Object.keys(errors).length ? null : {
    ...draft, ...numbers, name, default_headers: defaultHeaders, client_kwargs: clientKwargs,
  }, errors };
}

export function generateDuplicateName(sourceName: string, existingNames: string[]): string {
  let index = 1;
  while (existingNames.includes(`${sourceName}${index}`)) index++;
  return `${sourceName}${index}`;
}

export function sameLlmProfile(a: LlmProfile, b: LlmProfile): boolean {
  return LLM_PROFILE_FIELDS.every((field) => {
    if (field === "default_headers" || field === "client_kwargs") return sameJsonValue(a[field], b[field]);
    return a[field] === b[field];
  });
}

export function sameLlmProfileDraft(draft: LlmProfileDraft, baseline: LlmProfile): boolean {
  const baselineDraft = createLlmProfileDraft(baseline);
  for (const field of LLM_PROFILE_FIELDS) {
    if (LLM_JSON_FIELDS.some((jsonField) => jsonField === field)) continue;
    if (draft[field] !== baselineDraft[field]) return false;
  }
  try {
    return sameJsonValue(parseLlmDefaultHeaders(draft.default_headers), baseline.default_headers)
      && sameJsonValue(parseLlmClientKwargs(draft.client_kwargs), baseline.client_kwargs);
  } catch (error) {
    if (!(error instanceof SyntaxError || error instanceof TypeError)) throw error;
    return false;
  }
}
