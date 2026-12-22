import React, { useCallback, useEffect, useImperativeHandle, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import type { PendingImage, PendingAudio, PendingVideo } from "../hooks/useWebSocket";
import MentionMenu, { type MentionItem } from "./MentionMenu";
import RouteAgentMenu from "./RouteAgentMenu";
import {
  buildRouteAgentRows, buildRouteTag,
  type RouteAgentRow, type RouteKind, type RouteSpecial,
} from "./routeTagMenu";
import { DIMENSIONS } from "../constants/dimensions";
import { TIMING } from "../constants/timing";
import { fetchJsonWithTimeout } from "../services/fetchJsonWithTimeout";
import errorLabels from "../services/httpErrorLabels.json";
import { createPendingMediaChip, migratePendingMediaChips, pendingMediaSelector, readPendingMediaChip } from "../utils/pendingMediaChip";
import MediaPlayer from "./primitives/MediaPlayer";
import ProjectDialog from "./primitives/ProjectDialog";
import mediaLabels from "./primitives/mediaPlaybackLabels.json";
import mentionLabels from "./mentionLabels.json";

const inlineAttachmentSelector = `.input-inline-image, ${pendingMediaSelector}`;
const ATOMIC_CHIP_SELECTOR = ".input-mention-chip, .input-route-chip";
const EMPTY_ROUTE_AGENTS: readonly string[] = [];

interface RichInputProps {
  value: string;
  onChange: (html: string, text: string) => void;
  onSend: () => void;
  onPasteImage: (file: File) => Promise<{ id: string; dataUrl: string } | null>;
  onRemoveImage: (id: string) => void;
  pendingImages: PendingImage[];
  onPasteAudio: (file: File) => Promise<{ id: string; dataUrl: string } | null>;
  onRemoveAudio: (id: string) => void;
  pendingAudios: PendingAudio[];
  onPasteVideo: (file: File) => Promise<{ id: string; dataUrl: string } | null>;
  onRemoveVideo: (id: string) => void;
  pendingVideos: PendingVideo[];
  preloadMentions?: boolean;
  disabled?: boolean;
  placeholder?: string;
  /** 当前 Loop 的只读运行时 Agent 名单；为空时不提供 @ 路由标签菜单。 */
  routeAgents?: readonly string[];
  routePrimaryAgent?: string | null;
}

// ── mention 状态 ──────────────────────────────────────────────

interface MentionState {
  trigger: "" | "@" | "/";
  stage: "none" | "route-kind" | "route-agents" | "reference";
  query: string;
  range: Range | null;
  items: MentionItem[];
  routeKind: RouteKind | null;
  routeSpecial: RouteSpecial | null;
  routeAgents: string[];
  selectedIndex: number;
  position: { x: number; y: number; openUpward: boolean };
}

const MENTION_NONE: MentionState = {
  trigger: "",
  stage: "none",
  query: "",
  range: null,
  items: [],
  routeKind: null,
  routeSpecial: null,
  routeAgents: [],
  selectedIndex: 0,
  position: { x: 0, y: 0, openUpward: false },
};

const ROUTE_KIND_ITEMS: MentionItem[] = [
  {
    id: "route-kind:visible",
    kind: "route-kind",
    routeKind: "visible",
    label: mentionLabels.routeVisibleKindLabel,
    description: mentionLabels.routeVisibleKindDescription,
    icon: "route-visible",
    group: "route",
  },
  {
    id: "route-kind:response",
    kind: "route-kind",
    routeKind: "response",
    label: mentionLabels.routeResponseKindLabel,
    description: mentionLabels.routeResponseKindDescription,
    icon: "route-response",
    group: "route",
  },
];

function buildRouteKindItems(query: string): MentionItem[] {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return [...ROUTE_KIND_ITEMS];
  return ROUTE_KIND_ITEMS.filter((item) => item.label.toLowerCase().includes(normalized)
    || (item.description ?? "").toLowerCase().includes(normalized)
    || (item.routeKind ?? "").includes(normalized));
}

function emptyElementSibling(node: Node, direction: "previous" | "next"): HTMLElement | null {
  let current: ChildNode | null = direction === "previous" ? node.previousSibling : node.nextSibling;
  while (current && current.nodeType === Node.TEXT_NODE && !(current.textContent || "").length) {
    current = direction === "previous" ? current.previousSibling : current.nextSibling;
  }
  return current instanceof HTMLElement ? current : null;
}

function adjacentAtomicChip(range: Range, direction: "backward" | "forward"): HTMLElement | null {
  if (!range.collapsed) return null;
  const container = range.startContainer;
  if (container.nodeType === Node.TEXT_NODE) {
    if (direction === "backward") {
      if (range.startOffset > 0) return null;
      const previous = emptyElementSibling(container, "previous");
      return previous?.matches(ATOMIC_CHIP_SELECTOR) ? previous : null;
    }
    if (range.startOffset < (container.textContent || "").length) return null;
    const next = emptyElementSibling(container, "next");
    return next?.matches(ATOMIC_CHIP_SELECTOR) ? next : null;
  }
  if (container.nodeType === Node.ELEMENT_NODE) {
    const element = container as HTMLElement;
    const child = direction === "backward"
      ? element.childNodes[range.startOffset - 1]
      : element.childNodes[range.startOffset];
    return child instanceof HTMLElement && child.matches(ATOMIC_CHIP_SELECTOR) ? child : null;
  }
  return null;
}

// ── 数据加载 (带 TTL 缓存) ────────────────────────────────────

const CACHE_TTL = 30_000; // 30 秒后过期，确保 agent 运行中新增的文件/skill 能同步

// skills 缓存
let _skillsCache: { items: MentionItem[]; ts: number } | null = null;
async function loadSkillItems(): Promise<MentionItem[]> {
  if (_skillsCache && Date.now() - _skillsCache.ts < CACHE_TTL) {
    return _skillsCache.items;
  }
  const items = await fetchJsonWithTimeout("/api/skills/list", {},
    { timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT, phase: "skill-mentions" }, (value) => {
      if (!value || typeof value !== "object" || !("skills" in value) || !Array.isArray(value.skills)) throw new Error("Invalid skills list response");
      return value.skills.map((entry: unknown): MentionItem => {
        if (!entry || typeof entry !== "object" || !("name" in entry) || typeof entry.name !== "string"
          || !("description" in entry) || typeof entry.description !== "string") throw new Error("Invalid skill entry");
        return {
          id: entry.name, label: entry.name, description: entry.description,
          icon: "skill", group: "skill", kind: "skill",
        };
      });
    });
  _skillsCache = { items, ts: Date.now() };
  return items;
}

// agentspace 目录缓存: dir → { items, ts }
const _agentspaceDirCache = new Map<string, { items: MentionItem[]; ts: number }>();

async function loadAgentspaceItems(query: string): Promise<MentionItem[]> {
  const dir = query.includes("/") ? query.substring(0, query.lastIndexOf("/")) : "";
  const filter = query.includes("/") ? query.substring(query.lastIndexOf("/") + 1) : query;
  const cached = _agentspaceDirCache.get(dir);
  let entries: MentionItem[];
  if (cached && Date.now() - cached.ts < CACHE_TTL) entries = cached.items;
  else {
    entries = await fetchJsonWithTimeout(`/api/agentspace/list?path=${encodeURIComponent(dir)}`, {},
      { timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT, phase: "file-mentions" }, (value) => {
        if (!value || typeof value !== "object" || !("entries" in value) || !Array.isArray(value.entries)) throw new Error("Invalid directory response");
        return value.entries.map((entry: unknown): MentionItem => {
          if (!entry || typeof entry !== "object" || !("name" in entry) || typeof entry.name !== "string"
            || !("type" in entry) || (entry.type !== "dir" && entry.type !== "file")) throw new Error("Invalid directory entry");
          return {
            id: dir ? `${dir}/${entry.name}` : entry.name,
            label: entry.name,
            description: entry.type === "dir" ? errorLabels.directoryLabel : "",
            icon: entry.type === "dir" ? "dir" : "file",
            group: "file",
            kind: entry.type === "dir" ? "dir" : "file",
          };
        });
      });
    _agentspaceDirCache.set(dir, { items: entries, ts: Date.now() });
  }
  return filter ? entries.filter((entry) => entry.label.toLowerCase().includes(filter.toLowerCase())) : entries;
}

// ── 组件 ──────────────────────────────────────────────────────

const RichInput = React.forwardRef<HTMLDivElement, RichInputProps>(function RichInput({
  value,
  onChange,
  onSend,
  onPasteImage,
  onRemoveImage,
  pendingImages,
  onPasteAudio,
  onRemoveAudio,
  pendingAudios,
  onPasteVideo,
  onRemoveVideo,
  pendingVideos,
  preloadMentions = true,
  disabled,
  placeholder,
  routeAgents = EMPTY_ROUTE_AGENTS,
  routePrimaryAgent = null,
}, ref) {
  const innerRef = useRef<HTMLDivElement>(null);
  useImperativeHandle(ref, () => innerRef.current!);
  const divRef = innerRef;
  const [isEmpty, setIsEmpty] = useState(!value);
  const [mediaPreview, setMediaPreview] = useState<ReturnType<typeof readPendingMediaChip> | null>(null);
  const [mention, setMention] = useState<MentionState>(MENTION_NONE);
  const [mentionError, setMentionError] = useState<{ trigger: string; query: string; message: string } | null>(null);
  const mentionLoadGeneration = useRef(0);
  const mentionRef = useRef<MentionState>(MENTION_NONE);
  mentionRef.current = mention;
  const loadTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const routeAgentsRef = useRef(routeAgents);
  routeAgentsRef.current = routeAgents;

  const autoResize = useCallback(() => {
    const el = divRef.current;
    if (!el) return;
    // 读取当前 CSS min-height（空态 80px / 非空态 36px），作为是否需要 inline height 的阈值
    const cssMinHeight = parseFloat(getComputedStyle(el).minHeight) || 0;
    el.style.height = "auto";
    // 临时移除 min-height 以读取纯内容驱动高度，避免空态 min-height:80px 撑高 scrollHeight
    el.style.minHeight = "0px";
    const contentHeight = el.scrollHeight;
    el.style.minHeight = ""; // 恢复 CSS min-height 兜底
    if (contentHeight <= cssMinHeight) {
      // 内容不超过 min-height：清空 inline height，让 CSS min-height 接管。
      // 这样在空态不会把被 min-height 撑起的 80px 固化为 inline height，
      // 脱离空态后自然回落到非空态 min-height，避免残留额外高度。
      el.style.height = "";
    } else {
      el.style.height = Math.min(contentHeight, DIMENSIONS.INPUT_MAX_SCROLL) + "px";
    }
  }, []);

  const notifyChange = () => {
    const el = divRef.current;
    if (!el) return;
    const html = el.innerHTML;
    const text = el.innerText || "";
    setIsEmpty(!text.trim() && !el.querySelector(`${inlineAttachmentSelector}, ${ATOMIC_CHIP_SELECTOR}`));
    onChange(html, text);
  };

  // 组件挂载时预加载 / 菜单的根目录和技能列表，让首次 / 能立刻显示菜单
  useEffect(() => {
    if (!preloadMentions) return;
    void loadAgentspaceItems("").catch(() => {});
    void loadSkillItems().catch(() => {});
  }, [preloadMentions]);

  useEffect(() => {
    const el = divRef.current;
    if (!el) return;
    const currentText = el.innerText || "";
    if (value !== el.innerHTML && value !== currentText) {
      el.innerHTML = value;
      migratePendingMediaChips(el);
      setMediaPreview(null);
      setIsEmpty(!el.innerText?.trim() && !el.querySelector(`${inlineAttachmentSelector}, ${ATOMIC_CHIP_SELECTOR}`));
      autoResize();
    }
  }, [value, autoResize]);

  useEffect(() => {
    const el = divRef.current;
    if (!el) return;
    const ids = new Set(pendingImages.map((img) => img.id));
    el.querySelectorAll<HTMLSpanElement>(".input-inline-image").forEach((node) => {
      if (!ids.has(node.dataset.imageId || "")) {
        node.remove();
      }
    });
    setIsEmpty(!el.innerText?.trim() && !el.querySelector(`${inlineAttachmentSelector}, ${ATOMIC_CHIP_SELECTOR}`));
  }, [pendingImages]);

  useEffect(() => {
    const el = divRef.current;
    if (!el) return;
    const audioIds = new Set(pendingAudios.map((au) => au.id));
    el.querySelectorAll<HTMLSpanElement>(".input-inline-audio").forEach((node) => {
      if (!audioIds.has(node.dataset.audioId || "")) {
        node.remove();
      }
    });
    setIsEmpty(!el.innerText?.trim() && !el.querySelector(`.input-inline-image, .input-inline-audio, ${ATOMIC_CHIP_SELECTOR}`));
  }, [pendingAudios]);

  useEffect(() => {
    const el = divRef.current;
    if (!el) return;
    const videoIds = new Set(pendingVideos.map((vd) => vd.id));
    el.querySelectorAll<HTMLSpanElement>(".input-inline-video").forEach((node) => {
      if (!videoIds.has(node.dataset.videoId || "")) {
        node.remove();
      }
    });
    setIsEmpty(!el.innerText?.trim() && !el.querySelector(`.input-inline-image, .input-inline-audio, .input-inline-video, ${ATOMIC_CHIP_SELECTOR}`));
  }, [pendingVideos]);

  // 自动插入新的音频块到输入框
  useEffect(() => {
    const el = divRef.current;
    if (!el) return;

    for (const audio of pendingAudios) {
      // 检查是否已经存在
      const existing = el.querySelector(`[data-audio-id="${audio.id}"]`);
      if (existing) continue;

      el.appendChild(createPendingMediaChip("audio", audio.id, audio.dataUrl));
    }

    notifyChange();
    autoResize();
  }, [pendingAudios, onRemoveAudio]);

  // 自动插入新的视频块到输入框
  useEffect(() => {
    const el = divRef.current;
    if (!el) return;

    for (const video of pendingVideos) {
      const existing = el.querySelector(`[data-video-id="${video.id}"]`);
      if (existing) continue;

      el.appendChild(createPendingMediaChip("video", video.id, video.dataUrl));
    }

    notifyChange();
    autoResize();
  }, [pendingVideos, onRemoveVideo]);

  useEffect(() => {
    if (disabled) {
      setMention(MENTION_NONE);
      setMediaPreview(null);
    } else autoResize();
  }, [disabled, autoResize]);

  // ── mention 核心逻辑 ─────────────────────────────────────────

  // 检测光标前是否有未完成的 @ 或 / 触发。
  // @ 只用于路由标签两级智能填充；/ 用于技能与工作空间文件引用。
  const detectMention = useCallback(() => {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return;
    const range = sel.getRangeAt(0);
    if (!divRef.current?.contains(range.commonAncestorContainer)) return;

    // 取光标所在文本节点中光标之前的文本
    const node = range.startContainer;
    if (node.nodeType !== Node.TEXT_NODE) {
      setMention(MENTION_NONE);
      return;
    }
    const textBefore = (node.textContent || "").substring(0, range.startOffset);

    // / 仅在输入开头或空白之后触发；路径中的 / 是分隔符，不重复触发菜单。
    const atIdx = textBefore.lastIndexOf("@");
    let slashIdx = -1;
    for (let index = textBefore.lastIndexOf("/"); index >= 0; index = textBefore.lastIndexOf("/", index - 1)) {
      if (index === 0 || /\s/.test(textBefore[index - 1])) {
        slashIdx = index;
        break;
      }
    }
    const triggerIdx = Math.max(atIdx, slashIdx);
    if (triggerIdx === -1) {
      setMention((previous) => previous.stage === "none" ? previous : MENTION_NONE);
      return;
    }

    const triggerChar = textBefore[triggerIdx] as "@" | "/";
    const query = textBefore.substring(triggerIdx + 1);

    // 触发字符和查询文本之间不能有空格或换行
    if (/[\s\n]/.test(query)) {
      setMention((previous) => previous.stage === "none" ? previous : MENTION_NONE);
      return;
    }
    if (triggerChar === "@") {
      if (!routeAgentsRef.current.length) {
        setMention((previous) => previous.stage === "none" ? previous : MENTION_NONE);
        return;
      }
      // 用户直接键入完整路由标签正文时不再弹菜单，避免拦截后续输入与发送。
      if (/^[A-Za-z_-]+\s*\(/.test(query)) {
        setMention((previous) => previous.stage === "none" ? previous : MENTION_NONE);
        return;
      }
    }

    // 计算菜单位置: 使用视口坐标 (position:fixed)，避免 absolute 超出视口时撑大页面
    const probeRange = document.createRange();
    probeRange.setStart(node, triggerIdx);
    probeRange.setEnd(node, triggerIdx + 1);
    const probeRect = probeRange.getBoundingClientRect();
    const spaceBelow = window.innerHeight - probeRect.bottom;
    const openUpward = spaceBelow < DIMENSIONS.MENU_MAX_HEIGHT && probeRect.top > DIMENSIONS.MENU_MAX_HEIGHT;
    const menuX = probeRect.left;
    const menuY = openUpward ? probeRect.top : probeRect.bottom;
    const position = { x: menuX, y: menuY, openUpward };

    setMention((previous) => {
      if (triggerChar === "@") {
        if (previous.stage === "route-agents" && previous.trigger === "@" && previous.routeKind) {
          return {
            ...previous, query, range: range.cloneRange(), selectedIndex: 0, position,
          };
        }
        return {
          trigger: "@", stage: "route-kind", query, range: range.cloneRange(),
          items: buildRouteKindItems(query), routeKind: null, routeSpecial: null,
          routeAgents: [], selectedIndex: 0, position,
        };
      }
      return {
        trigger: "/", stage: "reference", query, range: range.cloneRange(),
        items: [], routeKind: null, routeSpecial: null, routeAgents: [],
        selectedIndex: 0, position,
      };
    });
  }, []);

  // / 菜单加载技能与工作空间文件；@ 两级菜单同步过滤，不访问网络。
  useEffect(() => {
    if (loadTimer.current) clearTimeout(loadTimer.current);
    const generation = ++mentionLoadGeneration.current;
    setMentionError(null);
    if (mention.stage !== "reference") return;
    const query = mention.query;
    const owns = () => generation === mentionLoadGeneration.current
      && mentionRef.current.stage === "reference" && mentionRef.current.query === query;
    loadTimer.current = setTimeout(() => {
      void (async () => {
        const [skillsResult, filesResult] = await Promise.allSettled([
          loadSkillItems(),
          loadAgentspaceItems(query),
        ]);
        const items: MentionItem[] = [];
        if (skillsResult.status === "fulfilled") {
          const normalized = query.toLowerCase();
          const filtered = normalized
            ? skillsResult.value.filter((item) => item.label.toLowerCase().includes(normalized))
            : skillsResult.value;
          items.push(...filtered);
        }
        if (filesResult.status === "fulfilled") items.push(...filesResult.value);
        if (!owns()) return;
        setMention((previous) => previous.stage !== "reference" || previous.query !== query
          ? previous : { ...previous, items, selectedIndex: 0 });
        const failures = [skillsResult, filesResult].filter((result): result is PromiseRejectedResult => result.status === "rejected");
        if (failures.length) {
          const first = failures[0].reason;
          setMentionError({
            trigger: "/", query,
            message: `${errorLabels.mentionLoadFailed}: ${first instanceof Error ? first.message : errorLabels.requestFailed}`,
          });
        }
      })();
    }, TIMING.INPUT_DEBOUNCE);
    return () => {
      mentionLoadGeneration.current += 1;
      if (loadTimer.current) clearTimeout(loadTimer.current);
    };
  }, [mention.stage, mention.query]);

  // ── 替换触发文本 ─────────────────────────────────────────────

  const deleteMentionTrigger = useCallback((): Range | null => {
    const m = mentionRef.current;
    if (!m.range) return null;
    const container = m.range.startContainer;
    if (container.nodeType !== Node.TEXT_NODE) return null;
    const start = m.range.startOffset - (m.trigger.length + m.query.length);
    if (start < 0) return null;
    const sel = window.getSelection();
    if (!sel) return null;
    const delRange = document.createRange();
    delRange.setStart(container, start);
    delRange.setEnd(container, m.range.startOffset);
    sel.removeAllRanges();
    sel.addRange(m.range);
    delRange.deleteContents();
    const insertionRange = document.createRange();
    insertionRange.setStart(delRange.startContainer, delRange.startOffset);
    insertionRange.collapse(true);
    return insertionRange;
  }, []);

  const transitionToRouteAgents = (routeKind: RouteKind) => {
    const m = mentionRef.current;
    if (m.trigger !== "@" || m.stage !== "route-kind") return;
    const insertionRange = deleteMentionTrigger();
    if (!insertionRange) return;
    const atNode = document.createTextNode("@");
    insertionRange.insertNode(atNode);
    const caret = document.createRange();
    caret.setStart(atNode, 1);
    caret.collapse(true);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(caret);
    const next: MentionState = {
      ...m,
      stage: "route-agents",
      query: "",
      range: caret.cloneRange(),
      items: [],
      routeKind,
      routeSpecial: null,
      routeAgents: [],
      selectedIndex: 0,
    };
    mentionRef.current = next;
    setMention(next);
    notifyChange();
    autoResize();
  };

  const toggleRouteRow = (row: RouteAgentRow) => {
    setMention((previous) => {
      if (previous.stage !== "route-agents" || !previous.routeKind) return previous;
      if (row.kind === "special" && row.special) {
        if (previous.routeSpecial === row.special) return { ...previous, routeSpecial: null };
        return { ...previous, routeSpecial: row.special, routeAgents: [] };
      }
      if (row.kind === "agent" && row.name) {
        if (previous.routeSpecial !== null) {
          return { ...previous, routeSpecial: null, routeAgents: [row.name] };
        }
        const exists = previous.routeAgents.includes(row.name);
        return {
          ...previous,
          routeAgents: exists
            ? previous.routeAgents.filter((name) => name !== row.name)
            : [...previous.routeAgents, row.name],
        };
      }
      return previous;
    });
  };

  const confirmRouteTag = () => {
    const m = mentionRef.current;
    if (m.stage !== "route-agents" || !m.routeKind) return;
    let tagText = buildRouteTag(m.routeKind, m.routeSpecial, m.routeAgents, routeAgentsRef.current);
    if (!tagText) {
      // 未显式勾选时按当前高亮项智能填充单个 Agent / 全体 / 无人。
      const rows = buildRouteAgentRows(
        m.routeKind, m.query, routeAgentsRef.current, routePrimaryAgent,
        m.routeSpecial, m.routeAgents,
      );
      const row = rows[m.selectedIndex];
      if (row?.kind === "agent" && row.name) {
        tagText = buildRouteTag(m.routeKind, null, [row.name], routeAgentsRef.current);
      } else if (row?.kind === "special" && row.special) {
        tagText = buildRouteTag(m.routeKind, row.special, [], routeAgentsRef.current);
      }
    }
    if (!tagText) return;
    const insertionRange = deleteMentionTrigger();
    if (!insertionRange) return;
    const chip = document.createElement("span");
    chip.className = `input-route-chip input-route-chip-${m.routeKind}`;
    chip.contentEditable = "false";
    chip.dataset.routeKind = m.routeKind;
    chip.dataset.routeTag = tagText;
    chip.textContent = tagText;
    chip.setAttribute("aria-label", tagText);
    insertionRange.insertNode(chip);
    const space = document.createTextNode("\u00A0");
    insertionRange.setStartAfter(chip);
    insertionRange.collapse(true);
    insertionRange.insertNode(space);
    insertionRange.setStartAfter(space);
    insertionRange.collapse(true);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(insertionRange);
    mentionRef.current = MENTION_NONE;
    setMention(MENTION_NONE);
    notifyChange();
    autoResize();
  };

  const insertReferenceItem = (item: MentionItem) => {
    const insertionRange = deleteMentionTrigger();
    if (!insertionRange) return;
    // 目录选择用于继续导航：保留 / 路径文本并追加 /，让菜单立即查询子目录。
    // 目录不生成不可编辑 chip，鼠标点击、Tab 和 Enter 都不会结束输入。
    if (item.kind === "dir") {
      const directoryText = document.createTextNode(`/${item.id}/`);
      insertionRange.insertNode(directoryText);
      insertionRange.setStartAfter(directoryText);
      insertionRange.collapse(true);
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(insertionRange);
      notifyChange();
      autoResize();
      detectMention();
      return;
    }

    // 创建不可编辑的 chip 节点
    const chip = document.createElement("span");
    chip.className = "input-mention-chip";
    chip.contentEditable = "false";
    chip.dataset.mentionType = item.kind;
    chip.dataset.mentionValue = item.id;
    chip.textContent = item.kind === "skill" ? `/skill:${item.id}` : `ws:${item.id}`;
    const space = document.createTextNode("\u00A0");
    insertionRange.insertNode(chip);
    insertionRange.setStartAfter(chip);
    insertionRange.collapse(true);
    insertionRange.insertNode(space);
    insertionRange.setStartAfter(space);
    insertionRange.collapse(true);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(insertionRange);
    mentionRef.current = MENTION_NONE;
    setMention(MENTION_NONE);
    notifyChange();
    autoResize();
  };

  const activateMentionItem = (item: MentionItem) => {
    if (item.kind === "route-kind" && item.routeKind) {
      transitionToRouteAgents(item.routeKind);
      return;
    }
    insertReferenceItem(item);
  };

  // ── 事件处理 ─────────────────────────────────────────────────

  const handleInput = () => {
    notifyChange();
    autoResize();
    detectMention();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled || e.nativeEvent.isComposing || (e.target instanceof Element && e.target.closest("button"))) return;
    const m = mentionRef.current;

    if (m.stage === "route-agents" && m.routeKind) {
      const rows = buildRouteAgentRows(
        m.routeKind, m.query, routeAgents, routePrimaryAgent,
        m.routeSpecial, m.routeAgents,
      );
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (rows.length) {
          setMention((prev) => prev.stage !== "route-agents" || !rows.length
            ? prev : { ...prev, selectedIndex: (prev.selectedIndex + 1) % rows.length });
        }
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        if (rows.length) {
          setMention((prev) => prev.stage !== "route-agents" || !rows.length
            ? prev : { ...prev, selectedIndex: (prev.selectedIndex - 1 + rows.length) % rows.length });
        }
        return;
      }
      if (e.key === " " || e.key === "Spacebar") {
        e.preventDefault();
        const row = rows[m.selectedIndex];
        if (row) toggleRouteRow(row);
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        confirmRouteTag();
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setMention(MENTION_NONE);
        return;
      }
    } else if (m.stage === "route-kind" || m.stage === "reference") {
      const menuOpen = m.items.length > 0;
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        if (menuOpen && m.items[m.selectedIndex]) activateMentionItem(m.items[m.selectedIndex]);
        return;
      }
      if (menuOpen) {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          setMention((prev) => prev.stage === "none" || !prev.items.length
            ? prev : { ...prev, selectedIndex: (prev.selectedIndex + 1) % prev.items.length });
          return;
        }
        if (e.key === "ArrowUp") {
          e.preventDefault();
          setMention((prev) => prev.stage === "none" || !prev.items.length
            ? prev : { ...prev, selectedIndex: (prev.selectedIndex - 1 + prev.items.length) % prev.items.length });
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          setMention(MENTION_NONE);
          return;
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        setMention(MENTION_NONE);
        return;
      }
    }

    // 退格/删除紧邻的不可编辑 chip 时整块移除，保持富文本原子编辑。
    if ((e.key === "Backspace" || e.key === "Delete") && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const sel = window.getSelection();
      if (sel && sel.rangeCount) {
        const chip = adjacentAtomicChip(sel.getRangeAt(0), e.key === "Backspace" ? "backward" : "forward");
        if (chip) {
          e.preventDefault();
          chip.remove();
          notifyChange();
          autoResize();
          detectMention();
          return;
        }
      }
    }

    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      onSend();
    }
  };

  // 退格删除 chip — 通过 nativeEvent 取 inputType 判断退格操作
  const handleBeforeInput = (e: React.InputEvent<HTMLDivElement>) => {
    const native = e.nativeEvent as unknown as InputEvent;
    const direction = native.inputType === "deleteContentBackward"
      ? "backward" : native.inputType === "deleteContentForward" ? "forward" : null;
    if (!direction) return;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return;
    const chip = adjacentAtomicChip(sel.getRangeAt(0), direction);
    if (!chip) return;
    e.preventDefault();
    chip.remove();
    notifyChange();
    autoResize();
    detectMention();
  };

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (disabled || !(e.target instanceof Element)) return;
    const target = e.target;
    const mediaChip = target.closest(pendingMediaSelector);
    if (mediaChip && target.closest(".input-inline-preview, .input-inline-remove")) {
      e.preventDefault();
      const media = readPendingMediaChip(mediaChip);
      if (target.closest(".input-inline-preview")) {
        if (media.src) setMediaPreview(media);
      } else {
        mediaChip.remove();
        if (media.id) (media.kind === "audio" ? onRemoveAudio : onRemoveVideo)(media.id);
        notifyChange();
        autoResize();
      }
      return;
    }
    const removeBtn = target.closest(".input-inline-remove");
    const imgWrapper = removeBtn?.closest<HTMLSpanElement>(".input-inline-image");
    if (imgWrapper) {
      const id = imgWrapper.dataset.imageId;
      if (id) onRemoveImage(id);
      imgWrapper.remove();
      e.preventDefault();
      notifyChange();
      autoResize();
    }
  };

  const handleBlur = (e: React.FocusEvent<HTMLDivElement>) => {
    // 如果焦点转移到菜单，不关闭
    const nextFocused = e.relatedTarget as HTMLElement | null;
    if (nextFocused?.closest?.(".mention-menu")) return;
    // 延迟关闭，给 mousedown 事件时间触发
    setTimeout(() => {
      const active = document.activeElement;
      if (!active?.closest?.(".mention-menu")) {
        setMention(MENTION_NONE);
      }
    }, TIMING.MENU_SCROLL_DEBOUNCE);
    notifyChange();
  };

  const insertNodeAtCursor = (node: Node) => {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) {
      divRef.current?.appendChild(node);
      return true;
    }
    const range = sel.getRangeAt(0);
    if (!divRef.current?.contains(range.commonAncestorContainer)) {
      divRef.current?.appendChild(node);
      return true;
    }
    range.deleteContents();
    range.insertNode(node);
    range.setStartAfter(node);
    range.setEndAfter(node);
    sel.removeAllRanges();
    sel.addRange(range);
    return true;
  };

  const handlePaste = async (e: ClipboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    const items = e.clipboardData?.files;
    const imageFiles = items ? Array.from(items).filter((f) => f.type.startsWith("image/")) : [];
    const audioFiles = items ? Array.from(items).filter((f) => f.type.startsWith("audio/")) : [];
    const videoFiles = items ? Array.from(items).filter((f) => f.type.startsWith("video/")) : [];

    if (imageFiles.length > 0 || audioFiles.length > 0 || videoFiles.length > 0) {
      e.preventDefault();
      for (const file of imageFiles) {
        const result = await onPasteImage(file);
        if (!result) continue;
        const { id, dataUrl } = result;
        const wrapper = document.createElement("span");
        wrapper.className = "input-inline-image";
        wrapper.contentEditable = "false";
        wrapper.dataset.imageId = id;
        wrapper.innerHTML = `<img src="${dataUrl}" alt="" /><button type="button" class="input-inline-remove">×</button>`;
        wrapper.querySelector(".input-inline-remove")?.addEventListener("click", () => {
          onRemoveImage(id);
          wrapper.remove();
          notifyChange();
          autoResize();
        });
        insertNodeAtCursor(wrapper);
      }
      for (const file of audioFiles) {
        const result = await onPasteAudio(file);
        if (!result) continue;
        const { id, dataUrl } = result;
        insertNodeAtCursor(createPendingMediaChip("audio", id, dataUrl));
      }
      for (const file of videoFiles) {
        const result = await onPasteVideo(file);
        if (!result) continue;
        const { id, dataUrl } = result;
        insertNodeAtCursor(createPendingMediaChip("video", id, dataUrl));
      }
      notifyChange();
      autoResize();
      return;
    }

    // 拦截非图片文本粘贴，仅插入纯文本以去除 HTML 样式
    const text = e.clipboardData?.getData("text/plain");
    if (text !== undefined) {
      e.preventDefault();
      const textNode = document.createTextNode(text);
      insertNodeAtCursor(textNode);
      notifyChange();
      autoResize();
    }
  };

  const menuOpen = !disabled && (mention.stage === "route-kind" || mention.stage === "reference")
    && mention.items.length > 0;
  const routeMenuOpen = !disabled && mention.stage === "route-agents" && mention.routeKind !== null;

  return (
    <div className="rich-input-wrapper">
      <div
        ref={divRef}
        className="rich-input"
        contentEditable={!disabled}
        onInput={handleInput}
        onKeyDown={handleKeyDown}
        onBeforeInput={handleBeforeInput}
        onPaste={handlePaste}
        onClick={handleClick}
        onBlur={handleBlur}
        data-placeholder={placeholder}
        suppressContentEditableWarning
      />
      {mention.stage === "reference" && mentionError?.trigger === mention.trigger && mentionError.query === mention.query && (
        <div role="status" className="tag-editor-error">{mentionError.message}</div>
      )}
      {menuOpen && (
        <MentionMenu
          items={mention.items}
          selectedIndex={mention.selectedIndex}
          onSelect={activateMentionItem}
          position={mention.position}
        />
      )}
      {routeMenuOpen && mention.routeKind && (
        <RouteAgentMenu
          routeKind={mention.routeKind}
          query={mention.query}
          agents={routeAgents}
          primaryAgent={routePrimaryAgent}
          special={mention.routeSpecial}
          selectedAgents={mention.routeAgents}
          selectedIndex={mention.selectedIndex}
          position={mention.position}
          onToggleRow={toggleRouteRow}
          onConfirm={confirmRouteTag}
        />
      )}
      {mediaPreview && !disabled && <ProjectDialog
        title={mediaPreview.kind === "audio" ? mediaLabels.previewAudio : mediaLabels.previewVideo}
        onClose={() => setMediaPreview(null)} actions={
          <button type="button" data-dialog-initial-focus className="modal-btn modal-btn--secondary"
            onClick={() => setMediaPreview(null)}>{mediaLabels.closePreview}</button>
        }>
        <MediaPlayer kind={mediaPreview.kind} src={mediaPreview.src} />
      </ProjectDialog>}
      {isEmpty && placeholder && (
        <div className="rich-input-placeholder">{placeholder}</div>
      )}
    </div>
  );
});

export default RichInput;
