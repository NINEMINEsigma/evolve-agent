import { ALL_INPUT_CHARACTERS } from "@origin/constants/inputTargets";
import type { MessageContent } from "@origin/types";
import { PREVIEW_MAIN_AGENT } from "../constants";

export interface ParsedRoutingTags {
  visibleCharacters?: string[];
  responseCharacters?: string[];
}

export interface RoutingResult {
  visibleCharacters: string[];
  responseCharacters: string[];
}

function tagNames(payload: string): string[] {
  return payload.split(",").map((name) => name.trim()).filter(Boolean);
}

function isAllReference(payload: string): boolean {
  const normalized = payload.toLowerCase();
  return normalized === "all" || normalized === ALL_INPUT_CHARACTERS;
}

function isNoneReference(payload: string): boolean {
  const normalized = payload.toLowerCase();
  return normalized === "" || normalized === "none" || normalized === "null";
}

export function messageText(content: MessageContent): string {
  if (typeof content === "string") return content;
  const parts: string[] = [];
  for (const block of content) if (block.type === "text") parts.push(block.text);
  return parts.join("\n");
}

/** Parse routing labels without stripping them from the message body. */
export function parseRoutingTags(text: string, roster: readonly string[]): ParsedRoutingTags {
  if (!text) return {};
  let visibleCharacters: string[] | undefined;
  let responseCharacters: string[] | undefined;
  const pattern = /@(\w+)\((.*?)\)/g;
  for (const match of text.matchAll(pattern)) {
    const key = match[1].toLowerCase();
    const payload = match[2].trim();
    if (key === "visible") {
      if (isNoneReference(payload)) visibleCharacters = [];
      else if (isAllReference(payload)) visibleCharacters = [ALL_INPUT_CHARACTERS];
      else {
        visibleCharacters ??= [];
        if (visibleCharacters.includes(ALL_INPUT_CHARACTERS)) continue;
        for (const name of tagNames(payload)) {
          if (!visibleCharacters.includes(name)) visibleCharacters.push(name);
        }
      }
    } else if (key === "response") {
      if (isNoneReference(payload)) responseCharacters = [];
      else if (isAllReference(payload)) responseCharacters = [...roster];
      else {
        responseCharacters ??= [];
        for (const name of tagNames(payload)) {
          if (!responseCharacters.includes(name)) responseCharacters.push(name);
        }
      }
    }
  }
  return {
    ...(visibleCharacters === undefined ? {} : { visibleCharacters }),
    ...(responseCharacters === undefined ? {} : { responseCharacters }),
  };
}

function cleanNames(values: readonly string[]): string[] {
  const cleaned: string[] = [];
  for (const value of values) {
    const name = value.trim();
    if (!name || cleaned.includes(name)) continue;
    cleaned.push(name);
  }
  return cleaned;
}

function normalizeResponseNames(values: readonly string[], roster: readonly string[]): string[] {
  const cleaned = cleanNames(values);
  if (cleaned.some((name) => isNoneReference(name))) return [];
  const expanded: string[] = [];
  for (const name of cleaned) {
    if (isAllReference(name)) {
      for (const agent of roster) if (!expanded.includes(agent)) expanded.push(agent);
    } else if (!expanded.includes(name)) {
      expanded.push(name);
    }
  }
  return expanded;
}

/** Resolve explicit route fields and inline tags together for a user message. */
export function resolveUserRouting(
  content: MessageContent,
  roster: readonly string[],
  explicitVisible?: readonly string[],
  explicitResponse?: readonly string[],
): RoutingResult {
  const tags = parseRoutingTags(messageText(content), roster);
  const visibleCharacters = tags.visibleCharacters !== undefined
    ? tags.visibleCharacters
    : explicitVisible !== undefined
      ? cleanNames(explicitVisible)
      : [ALL_INPUT_CHARACTERS];
  const responseCharacters = tags.responseCharacters !== undefined
    ? normalizeResponseNames(tags.responseCharacters, roster)
    : explicitResponse !== undefined && explicitResponse.length > 0
      ? normalizeResponseNames(explicitResponse, roster)
      : [PREVIEW_MAIN_AGENT];
  return { visibleCharacters, responseCharacters };
}

/** Agent replies default to all visible and no responders unless tags override them. */
export function resolveAgentRouting(content: MessageContent, roster: readonly string[]): RoutingResult {
  const tags = parseRoutingTags(messageText(content), roster);
  return {
    visibleCharacters: tags.visibleCharacters ?? [ALL_INPUT_CHARACTERS],
    responseCharacters: tags.responseCharacters !== undefined
      ? normalizeResponseNames(tags.responseCharacters, roster)
      : [],
  };
}

export function validResponseTargets(names: readonly string[], roster: readonly string[]): string[] {
  const targets: string[] = [];
  for (const name of names) {
    if (roster.includes(name) && !targets.includes(name)) targets.push(name);
  }
  return targets;
}
