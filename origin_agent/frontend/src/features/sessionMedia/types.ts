export const MEDIA_POLICIES = ["auto", "no_forward", "fixed_forward"] as const;
export type MediaPolicy = typeof MEDIA_POLICIES[number];

export function isMediaPolicy(value: unknown): value is MediaPolicy {
  return MEDIA_POLICIES.some((policy) => policy === value);
}

export type MediaType = "image" | "audio" | "video";
export type MediaRole = "user" | "assistant" | "system" | "tool";

export interface SessionMediaItemDto {
  media_id: string;
  history_index: number;
  block_index: number;
  media_type: MediaType;
  role: MediaRole;
  character_name: string | null;
  source_path: string | null;
  tool_call_id: string | null;
  media_policy: MediaPolicy;
  has_forward_description: boolean;
  mime_type: string | null;
  inline_payload_chars: number | null;
  preview_available: boolean;
}

export interface SessionMediaPolicyTotalsDto {
  count: number;
  inline_payload_chars: number;
  unknown_payload_count: number;
}

export interface SessionMediaAggregateDto {
  total_count: number;
  policy_totals: Record<MediaPolicy, SessionMediaPolicyTotalsDto>;
}

export interface SessionMediaListResponseDto extends SessionMediaAggregateDto {
  session_id: string;
  history_count: number;
  offset: number;
  limit: number;
  editable: boolean;
  items: SessionMediaItemDto[];
}

export interface SessionMediaUpdateResponseDto {
  session_id: string;
  item: SessionMediaItemDto;
}

export interface UseSessionMediaState {
  page: SessionMediaListResponseDto | null;
  aggregate: SessionMediaAggregateDto | null;
  offset: number;
  loading: boolean;
  error: string | null;
  stale: boolean;
  pendingIds: ReadonlySet<string>;
  itemErrors: Readonly<Record<string, string>>;
  refresh: () => Promise<void>;
  setOffset: (offset: number) => void;
  setPolicy: (item: SessionMediaItemDto, policy: MediaPolicy) => Promise<void>;
}

export interface MediaGalleryTileProps {
  item: SessionMediaItemDto;
  sessionId: string;
  index: number;
  pending: boolean;
  hasError: boolean;
  onOpen: (anchor: HTMLButtonElement) => void;
}

export interface MediaDetailsWindowProps {
  item: SessionMediaItemDto;
  sessionId: string;
  disabled: boolean;
  pending: boolean;
  error: string | null;
  onSetPolicy: (policy: MediaPolicy) => void;
  onClose: () => void;
}

export interface MediaPreviewProps {
  item: SessionMediaItemDto;
  sessionId: string;
  variant: "thumbnail" | "detail";
}
