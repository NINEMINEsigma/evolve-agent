import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSessionLlmSelection } from "./useSessionLlmSelection";
import type {
  LlmProfile, ApprovalProfileState, MetadataProfileState, ToolchainSummaryProfileState,
  ModalityProfileStates, ModalityType, LlmLoadStatus,
  LlmProfileChangeEvent, LlmProfileDeleteResult,
} from "../types";

import { isJsonObject, isStringMap } from "../utils/jsonValue";
import { isSoulFileName } from "../constants/llmProfile";
import { TIMING } from "../constants/timing";
import { fetchJsonWithTimeout } from "../services/fetchJsonWithTimeout";
import { decodeHttpErrorBody, HttpResponseError, isPreExecutionRejection } from "../services/httpErrors";

const errorText = (cause: unknown) => cause instanceof Error ? cause.message : String(cause);

async function responseError(response: Response): Promise<HttpResponseError> {
  return decodeHttpErrorBody(response.status, await response.text());
}
function profileReference(value: unknown): ApprovalProfileState {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid profile reference response");
  const data = value as Record<string, unknown>;
  if ((data.profile_name !== null && typeof data.profile_name !== "string")
    || (data.model !== null && typeof data.model !== "string") || typeof data.available !== "boolean") {
    throw new Error("Invalid profile reference response");
  }
  return data as unknown as ApprovalProfileState;
}
function modalityReferences(value: unknown): ModalityProfileStates {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid modality references response");
  const data = value as Record<string, unknown>;
  return { image: profileReference(data.image), audio: profileReference(data.audio), video: profileReference(data.video) };
}
function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((entry) => typeof entry === "string");
}
function isLlmProfile(value: unknown): value is LlmProfile {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const data = value as Record<string, unknown>;
  return ["name", "llm_client_name", "base_url", "model", "api_key", "reasoning_effort", "soul_file"].every((key) => typeof data[key] === "string")
    && isStringMap(data.default_headers) && isJsonObject(data.client_kwargs)
    && typeof data.force_read_media_as_user === "boolean"
    && typeof data.temperature === "number" && Number.isFinite(data.temperature)
    && ["max_output_tokens", "max_context_tokens"].every((key) => Number.isSafeInteger(data[key]))
    && ["vision_image_profile", "audio_profile", "vision_video_profile"].every((key) => data[key] === null || typeof data[key] === "string");
}
function mutationUncertain(error: HttpResponseError): boolean {
  return !(isPreExecutionRejection(error) || error.code === "profile_not_found" || error.code === "profile_conflict");
}

/** 写请求可能已到达服务端；编辑器必须先查询确认，不能盲目重试 POST。 */
export class LlmProfileMutationError extends Error {
  constructor(message: string, readonly uncertain: boolean) { super(message); }
}

async function mutateProfile<T>(method: string, body: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api/llm/profiles", {
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new LlmProfileMutationError("连接中断，保存结果尚未确认，请刷新确认后继续。", true);
  }
  try {
    if (!response.ok) {
      const error = await responseError(response);
      throw new LlmProfileMutationError(error.message, mutationUncertain(error));
    }
    const value: unknown = await response.json();
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid mutation response");
    return value as T;
  } catch (error) {
    if (error instanceof LlmProfileMutationError) throw error;
    throw new LlmProfileMutationError("Incomplete response; refresh to confirm the saved result", true);
  }
}

/** 审批和元数据引用共享请求状态，不共享具体值。GET、PUT及广播统一用代际收敛。 */
function useGlobalProfileReference(endpoint: string) {
  const [state, setState] = useState<ApprovalProfileState>({ profile_name: null, model: null, available: false });
  const stateRef = useRef(state);
  const [status, setStatus] = useState<LlmLoadStatus>("loading");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const generation = useRef(0);
  const publish = useCallback((value: ApprovalProfileState) => {
    stateRef.current = value;
    setState(value);
    setStatus("ready");
    setError(null);
  }, []);
  const receive = useCallback((value: ApprovalProfileState) => {
    generation.current++;
    publish(value);
  }, [publish]);
  const refresh = useCallback(async (): Promise<ApprovalProfileState> => {
    if (busyRef.current) return stateRef.current;
    const token = ++generation.current;
    setStatus("loading");
    try {
      const response = await fetch(endpoint, { cache: "no-store" });
      if (!response.ok) throw await responseError(response);
      const value = profileReference(await response.json());
      if (token === generation.current) publish(value);
      return value;
    } catch (cause) {
      if (token === generation.current) { setStatus("error"); setError(errorText(cause)); }
      throw cause;
    }
  }, [endpoint, publish]);
  const select = useCallback(async (profileName: string | null): Promise<ApprovalProfileState> => {
    if (busyRef.current) throw new Error("配置正在保存，请稍候。");
    busyRef.current = true;
    setBusy(true);
    const token = ++generation.current;
    try {
      const response = await fetch(endpoint, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile_name: profileName }),
      });
      if (!response.ok) throw await responseError(response);
      const data: unknown = await response.json();
      const value = profileReference(data && typeof data === "object" && "state" in data ? data.state : null);
      if (value.profile_name !== profileName) throw new Error("Profile reference mutation target mismatch");
      if (token === generation.current) publish(value);
      return stateRef.current;
    } catch (cause) {
      const failure = cause instanceof HttpResponseError
        ? new LlmProfileMutationError(cause.message, mutationUncertain(cause))
        : cause instanceof LlmProfileMutationError ? cause : new LlmProfileMutationError(errorText(cause), true);
      if (token === generation.current) setError(failure.message);
      throw failure;
    } finally {
      busyRef.current = false;
      setBusy(false);
      // 广播可以先于 PUT 返回；最终 GET 重新取得权威值而非用迟到响应覆盖。
      void refresh().catch(() => {});
    }
  }, [endpoint, publish, refresh]);
  useEffect(() => {
    void refresh().catch(() => {});
    return () => { generation.current++; };
  }, [refresh]);
  return { state, status, error, busy, refresh, select, receive };
}

function useGlobalModalityReferences(endpoint: string) {
  const emptyState: ModalityProfileStates = {
    image: { profile_name: null, model: null, available: false },
    audio: { profile_name: null, model: null, available: false },
    video: { profile_name: null, model: null, available: false },
  };
  const [states, setStates] = useState<ModalityProfileStates>(emptyState);
  const statesRef = useRef(states);
  const [statuses, setStatuses] = useState<Record<ModalityType, LlmLoadStatus>>({ image: "loading", audio: "loading", video: "loading" });
  const [errors, setErrors] = useState<Record<ModalityType, string | null>>({ image: null, audio: null, video: null });
  const [busy, setBusy] = useState<Record<ModalityType, boolean>>({ image: false, audio: false, video: false });
  const busyRef = useRef(busy);
  const revision = useRef(0);
  const publish = useCallback((value: ModalityProfileStates) => {
    statesRef.current = value;
    setStates(value);
    setStatuses({ image: "ready", audio: "ready", video: "ready" });
    setErrors({ image: null, audio: null, video: null });
  }, []);
  const refresh = useCallback(async (showLoading = true): Promise<ModalityProfileStates> => {
    const token = revision.current;
    if (showLoading) setStatuses({ image: "loading", audio: "loading", video: "loading" });
    try {
      const response = await fetch(endpoint, { cache: "no-store" });
      if (!response.ok) throw await responseError(response);
      const value = modalityReferences(await response.json());
      if (token === revision.current) publish(value);
      return value;
    } catch (cause) {
      if (token === revision.current) {
        setStatuses({ image: "error", audio: "error", video: "error" });
        setErrors({ image: errorText(cause), audio: errorText(cause), video: errorText(cause) });
      }
      throw cause;
    }
  }, [endpoint, publish]);
  const select = useCallback(async (mediaType: ModalityType, profileName: string | null) => {
    if (busyRef.current[mediaType]) throw new Error("配置正在保存，请稍候。");
    busyRef.current = { ...busyRef.current, [mediaType]: true };
    setBusy(busyRef.current);
    const token = ++revision.current;
    try {
      const response = await fetch(endpoint, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ media_type: mediaType, profile_name: profileName }),
      });
      if (!response.ok) throw await responseError(response);
      const raw: unknown = await response.json();
      const state = profileReference(raw && typeof raw === "object" && "state" in raw ? raw.state : null);
      if (state.profile_name !== profileName) throw new Error("Modality reference mutation target mismatch");
      if (token !== revision.current) return statesRef.current[mediaType];
      const next = { ...statesRef.current, [mediaType]: state } as ModalityProfileStates;
      statesRef.current = next;
      setStates(next);
      setStatuses((previous) => ({ ...previous, [mediaType]: "ready" }));
      setErrors((previous) => ({ ...previous, [mediaType]: null }));
      return state;
    } catch (cause) {
      const failure = cause instanceof HttpResponseError
        ? new LlmProfileMutationError(cause.message, mutationUncertain(cause))
        : cause instanceof LlmProfileMutationError ? cause : new LlmProfileMutationError(errorText(cause), true);
      if (token === revision.current) setErrors((previous) => ({ ...previous, [mediaType]: failure.message }));
      throw failure;
    } finally {
      busyRef.current = { ...busyRef.current, [mediaType]: false };
      setBusy(busyRef.current);
      void refresh(false).catch(() => {});
    }
  }, [endpoint, refresh]);
  const receive = useCallback((value: ModalityProfileStates) => {
    revision.current++;
    publish(value);
  }, [publish]);
  useEffect(() => {
    void refresh().catch(() => {});
    return () => { revision.current++; };
  }, [refresh]);
  return { states, statuses, errors, busy, refresh, select, receive };
}

export function useLlmProfiles(sessionId: string) {
  const [profiles, setProfiles] = useState<LlmProfile[]>([]);
  const profilesRef = useRef<LlmProfile[]>([]);
  const hasSnapshot = useRef(false);
  const requestGeneration = useRef(0);
  const mutationRevision = useRef(0);
  const [profilesStatus, setProfilesStatus] = useState<LlmLoadStatus>("loading");
  const [profilesError, setProfilesError] = useState<string | null>(null);
  const [profilesWarning, setProfilesWarning] = useState<string | null>(null);
  const notificationWarningRef = useRef<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [availableClients, setAvailableClients] = useState<string[]>([]);
  const [clientsStatus, setClientsStatus] = useState<LlmLoadStatus>("loading");
  const [clientsError, setClientsError] = useState<string | null>(null);
  const clientsGeneration = useRef(0);
  const [soulFiles, setSoulFiles] = useState<string[] | null>(null);
  const [soulFilesError, setSoulFilesError] = useState<string | null>(null);
  const soulFilesRequest = useRef<AbortController | null>(null);
  const approval = useGlobalProfileReference("/api/approval/profile");
  const metadata = useGlobalProfileReference("/api/metadata/profile");
  const toolchainSummary = useGlobalProfileReference("/api/toolchain-summary/profile");
  const modality = useGlobalModalityReferences("/api/modality/profiles");
  const selection = useSessionLlmSelection({ sessionId, profiles, profilesStatus });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;

  const publishProfiles = useCallback((next: LlmProfile[]) => {
    profilesRef.current = next;
    hasSnapshot.current = true;
    setProfiles(next);
    setProfilesStatus("ready");
    setProfilesError(null);
  }, []);
  const invalidateDirectory = useCallback(() => {
    requestGeneration.current++;
    mutationRevision.current++;
  }, []);
  const refreshProfiles = useCallback(async (): Promise<LlmProfile[]> => {
    const token = ++requestGeneration.current;
    const revision = mutationRevision.current;
    if (!hasSnapshot.current) setProfilesStatus("loading");
    try {
      const response = await fetch("/api/llm/profiles", { cache: "no-store" });
      if (!response.ok) throw await responseError(response);
      const data = await response.json();
      if (!Array.isArray(data.profiles) || !data.profiles.every(isLlmProfile)) throw new Error("Invalid profile list response");
      if (token !== requestGeneration.current || revision !== mutationRevision.current) {
        throw new DOMException("目录请求已被更新的请求取代", "AbortError");
      }
      publishProfiles(data.profiles as LlmProfile[]);
      setProfilesWarning(notificationWarningRef.current);
      return data.profiles as LlmProfile[];
    } catch (cause) {
      if (token === requestGeneration.current && revision === mutationRevision.current) {
        if (hasSnapshot.current) {
          setProfilesStatus("ready");
          setProfilesWarning(`配置刷新失败，保留已读取的数据：${errorText(cause)}`);
        } else {
          setProfilesStatus("error");
          setProfilesError(errorText(cause));
        }
      }
      throw cause;
    }
  }, [publishProfiles]);
  const refreshClients = useCallback(async (): Promise<void> => {
    const token = ++clientsGeneration.current;
    setClientsStatus("loading");
    try {
      const response = await fetch("/api/llm/clients", { cache: "no-store" });
      if (!response.ok) throw await responseError(response);
      const data = await response.json();
      if (!Array.isArray(data.clients) || data.clients.some((client: unknown) => typeof client !== "string")) {
        throw new Error("客户端列表格式无效");
      }
      if (token !== clientsGeneration.current) return;
      setAvailableClients(data.clients);
      setClientsStatus("ready");
      setClientsError(null);
    } catch (cause) {
      if (token === clientsGeneration.current) { setClientsStatus("error"); setClientsError(errorText(cause)); }
      throw cause;
    }
  }, []);
  const refreshSoulFiles = useCallback(async (): Promise<void> => {
    soulFilesRequest.current?.abort();
    const controller = new AbortController();
    soulFilesRequest.current = controller;
    setSoulFiles(null);
    setSoulFilesError(null);
    try {
      const files = await fetchJsonWithTimeout("/api/llm/soul-files", { signal: controller.signal }, {
        timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT, phase: "soul-files",
      }, (value) => {
        const entries = value && typeof value === "object" && "files" in value ? value.files : null;
        if (!isStringList(entries) || !entries.every(isSoulFileName) || new Set(entries).size !== entries.length) {
          throw new Error("Invalid SOUL file list response");
        }
        return entries;
      });
      if (soulFilesRequest.current === controller) setSoulFiles(files);
    } catch (cause) {
      if (soulFilesRequest.current === controller) setSoulFilesError(errorText(cause));
    } finally {
      if (soulFilesRequest.current === controller) soulFilesRequest.current = null;
    }
  }, []);
  useEffect(() => {
    void refreshProfiles().catch(() => {});
    void refreshClients().catch(() => {});
    return () => {
      requestGeneration.current++;
      clientsGeneration.current++;
      soulFilesRequest.current?.abort();
      soulFilesRequest.current = null;
    };
  }, [refreshProfiles, refreshClients]);

  const refreshReferences = useCallback(() => {
    void approval.refresh().catch(() => {});
    void metadata.refresh().catch(() => {});
    void toolchainSummary.refresh().catch(() => {});
  }, [approval.refresh, metadata.refresh, toolchainSummary.refresh]);
  const afterMutation = useCallback((failures?: string[]) => {
    setError(null);
    notificationWarningRef.current = failures?.length ? "配置已保存，但部分会话通知失败；请刷新受影响页面。" : null;
    setProfilesWarning(notificationWarningRef.current);
    void refreshProfiles().catch(() => {});
    refreshReferences();
  }, [refreshProfiles, refreshReferences]);

  const saveProfile = useCallback(async (originalName: string | null, profile: LlmProfile): Promise<LlmProfile> => {
    invalidateDirectory();
    try {
      const result = await mutateProfile<{ profile: LlmProfile; notification_failures?: string[] }>(
        originalName === null ? "POST" : "PUT",
        originalName === null ? profile : { profile_name: originalName, profile },
      );
      if (!isLlmProfile(result.profile) || (result.notification_failures !== undefined && !isStringList(result.notification_failures))) {
        throw new LlmProfileMutationError("保存响应缺少配置，请刷新确认。", true);
      }
      invalidateDirectory();
      if (originalName !== null && originalName !== result.profile.name) {
        selectionRef.current.handleProfileNameChange({ operation: "renamed", old_name: originalName, new_name: result.profile.name });
      }
      publishProfiles([
        ...profilesRef.current.filter((item) => item.name !== originalName && item.name !== result.profile.name),
        result.profile,
      ]);
      afterMutation(result.notification_failures);
      return result.profile;
    } catch (cause) { setError(errorText(cause)); throw cause; }
  }, [invalidateDirectory, publishProfiles, afterMutation]);
  const createProfile = useCallback((profile: LlmProfile) => saveProfile(null, profile), [saveProfile]);
  const updateProfile = useCallback((originalName: string, profile: LlmProfile) => saveProfile(originalName, profile), [saveProfile]);
  const deleteProfile = useCallback(async (profileName: string, replacementProfileName: string | null): Promise<LlmProfileDeleteResult> => {
    invalidateDirectory();
    try {
      const result = await mutateProfile<LlmProfileDeleteResult>("DELETE", {
        profile_name: profileName, replacement_profile_name: replacementProfileName,
      });
      if (result.deleted !== true || result.profile_name !== profileName
        || (result.replacement_profile_name !== null && typeof result.replacement_profile_name !== "string")
        || !isStringList(result.switched_sessions) || !isStringList(result.pending_sessions) || !isStringList(result.notification_failures)) {
        throw new LlmProfileMutationError("Incomplete delete confirmation; refresh to confirm", true);
      }
      invalidateDirectory();
      selectionRef.current.handleProfileNameChange({ operation: "deleted", old_name: profileName, new_name: result.replacement_profile_name });
      publishProfiles(profilesRef.current.filter((profile) => profile.name !== profileName));
      afterMutation(result.notification_failures);
      return result;
    } catch (cause) { setError(errorText(cause)); throw cause; }
  }, [invalidateDirectory, publishProfiles, afterMutation]);

  const handleProfileChanged = useCallback((event: LlmProfileChangeEvent) => {
    invalidateDirectory();
    selectionRef.current.handleProfileNameChange(event);
    // 名称广播的确定信息先反映到已有快照；即使随后 GET 失败，也不把新名称误当过期本地选择。
    if (event.old_name && hasSnapshot.current) {
      const target = event.new_name ?? null;
      const next = profilesRef.current
        .filter((profile) => !(event.operation === "deleted" && profile.name === event.old_name))
        .map((profile) => ({
          ...profile,
          name: event.operation !== "deleted" && profile.name === event.old_name && target ? target : profile.name,
          vision_image_profile: profile.vision_image_profile === event.old_name ? target : profile.vision_image_profile,
          audio_profile: profile.audio_profile === event.old_name ? target : profile.audio_profile,
          vision_video_profile: profile.vision_video_profile === event.old_name ? target : profile.vision_video_profile,
        }));
      publishProfiles(next);
    }
    setProfilesStatus("loading");
    void refreshProfiles().catch(() => {});
  }, [invalidateDirectory, publishProfiles, refreshProfiles]);
  const handleApprovalProfileChanged = useCallback((msg: {
    approval_profile_name?: string | null; approval_profile_model?: string | null; approval_profile_available?: boolean;
  }) => approval.receive({
    profile_name: msg.approval_profile_name ?? null, model: msg.approval_profile_model ?? null,
    available: msg.approval_profile_available ?? false,
  }), [approval.receive]);
  const handleMetadataProfileChanged = useCallback((msg: {
    metadata_profile_name?: string | null; metadata_profile_model?: string | null; metadata_profile_available?: boolean;
  }) => metadata.receive({
    profile_name: msg.metadata_profile_name ?? null, model: msg.metadata_profile_model ?? null,
    available: msg.metadata_profile_available ?? false,
  }), [metadata.receive]);
  const handleToolchainSummaryProfileChanged = useCallback((msg: {
    toolchain_summary_profile_name?: string | null; toolchain_summary_profile_model?: string | null; toolchain_summary_profile_available?: boolean;
  }) => toolchainSummary.receive({
    profile_name: msg.toolchain_summary_profile_name ?? null, model: msg.toolchain_summary_profile_model ?? null,
    available: msg.toolchain_summary_profile_available ?? false,
  }), [toolchainSummary.receive]);
  const handleModalityProfileChanged = useCallback((msg: {
    modality_vision_image_profile_name?: string | null;
    modality_vision_image_profile_model?: string | null;
    modality_vision_image_profile_available?: boolean;
    modality_audio_profile_name?: string | null;
    modality_audio_profile_model?: string | null;
    modality_audio_profile_available?: boolean;
    modality_vision_video_profile_name?: string | null;
    modality_vision_video_profile_model?: string | null;
    modality_vision_video_profile_available?: boolean;
  }) => modality.receive({
    image: {
      profile_name: msg.modality_vision_image_profile_name ?? null,
      model: msg.modality_vision_image_profile_model ?? null,
      available: msg.modality_vision_image_profile_available ?? false,
    },
    audio: {
      profile_name: msg.modality_audio_profile_name ?? null,
      model: msg.modality_audio_profile_model ?? null,
      available: msg.modality_audio_profile_available ?? false,
    },
    video: {
      profile_name: msg.modality_vision_video_profile_name ?? null,
      model: msg.modality_vision_video_profile_model ?? null,
      available: msg.modality_vision_video_profile_available ?? false,
    },
  }), [modality.receive]);
  const activeProfile = useMemo(() => selection.selectionStatus === "ready"
    ? profiles.find((profile) => profile.name === selection.activeProfileName) ?? null : null,
  [profiles, selection.activeProfileName, selection.selectionStatus]);

  return {
    ...selection, profiles, profilesStatus, profilesError, profilesWarning, activeProfile,
    availableClients, clientsStatus, clientsError, error,
    soulFiles, soulFilesError, refreshSoulFiles,
    refreshProfiles, refreshClients, createProfile, updateProfile, deleteProfile, handleProfileChanged,
    dismissProfilesWarning: () => { notificationWarningRef.current = null; setProfilesWarning(null); },
    approvalProfileState: approval.state, approvalProfileName: approval.state.profile_name,
    approvalProfile: profiles.find((profile) => profile.name === approval.state.profile_name) ?? null,
    approvalStatus: approval.status, approvalError: approval.error, approvalBusy: approval.busy,
    fetchApprovalProfile: approval.refresh, setApprovalProfile: approval.select, handleApprovalProfileChanged,
    metadataProfileState: metadata.state as MetadataProfileState, metadataProfileName: metadata.state.profile_name,
    metadataProfile: profiles.find((profile) => profile.name === metadata.state.profile_name) ?? null,
    metadataStatus: metadata.status, metadataError: metadata.error, metadataBusy: metadata.busy,
    fetchMetadataProfile: metadata.refresh, setMetadataProfile: metadata.select, handleMetadataProfileChanged,
    toolchainSummaryProfileState: toolchainSummary.state as ToolchainSummaryProfileState,
    toolchainSummaryProfileName: toolchainSummary.state.profile_name,
    toolchainSummaryProfile: profiles.find((profile) => profile.name === toolchainSummary.state.profile_name) ?? null,
    toolchainSummaryStatus: toolchainSummary.status, toolchainSummaryError: toolchainSummary.error,
    toolchainSummaryBusy: toolchainSummary.busy,
    fetchToolchainSummaryProfile: toolchainSummary.refresh, setToolchainSummaryProfile: toolchainSummary.select,
    handleToolchainSummaryProfileChanged,
    modalityProfileStates: modality.states,
    modalityImageStatus: modality.statuses.image,
    modalityAudioStatus: modality.statuses.audio,
    modalityVideoStatus: modality.statuses.video,
    modalityImageError: modality.errors.image,
    modalityAudioError: modality.errors.audio,
    modalityVideoError: modality.errors.video,
    modalityImageBusy: modality.busy.image,
    modalityAudioBusy: modality.busy.audio,
    modalityVideoBusy: modality.busy.video,
    fetchModalityProfiles: modality.refresh,
    setModalityProfile: modality.select,
    handleModalityProfileChanged,
  };
}

export type LlmProfileManager = ReturnType<typeof useLlmProfiles>;
