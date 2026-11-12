import type { JsonObject, JsonValue } from "../types/jsonValue";

function isPlainObject(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
  const prototype: unknown = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}

function validateJsonValue(value: unknown, active: Set<object>): value is JsonValue {
  if (value === null || typeof value === "string" || typeof value === "boolean") return true;
  if (typeof value === "number") return Number.isFinite(value);
  if (!Array.isArray(value) && !isPlainObject(value)) return false;
  if (active.has(value)) return false;
  active.add(value);
  try {
    return Array.isArray(value)
      ? value.every((item: unknown) => validateJsonValue(item, active))
      : Object.values(value).every((item) => validateJsonValue(item, active));
  } finally {
    active.delete(value);
  }
}

export function isJsonValue(value: unknown): value is JsonValue {
  return validateJsonValue(value, new Set());
}

export function isJsonObject(value: unknown): value is JsonObject {
  return isPlainObject(value) && isJsonValue(value);
}

export function isStringMap(value: unknown): value is Record<string, string> {
  return isPlainObject(value) && Object.values(value).every((item) => typeof item === "string");
}

export function sameJsonValue(left: JsonValue, right: JsonValue): boolean {
  if (left === right) return true;
  if (Array.isArray(left)) {
    return Array.isArray(right) && left.length === right.length
      && left.every((item, index) => sameJsonValue(item, right[index]));
  }
  if (left !== null && typeof left === "object") {
    if (right === null || typeof right !== "object" || Array.isArray(right)) return false;
    const keys = Object.keys(left);
    return keys.length === Object.keys(right).length
      && keys.every((key) => Object.prototype.hasOwnProperty.call(right, key)
        && sameJsonValue(left[key], right[key]));
  }
  return false;
}
