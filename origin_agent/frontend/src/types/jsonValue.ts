/** JSON data kept as objects until the transport boundary. */
export type JsonValue = null | string | boolean | number | JsonValue[] | JsonObject;
export interface JsonObject { [key: string]: JsonValue }
