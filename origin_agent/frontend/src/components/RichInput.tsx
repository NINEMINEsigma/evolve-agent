import React, { useCallback, useEffect, useImperativeHandle, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import type { PendingImage, PendingAudio, PendingVideo } from "../hooks/useWebSocket";
import MentionMenu, { type MentionItem } from "./MentionMenu";
import { DIMENSIONS } from "../constants/dimensions";
import { TIMING } from "../constants/timing";
import { fetchJsonWithTimeout } from "../services/fetchJsonWithTimeout";
import errorLabels from "../services/httpErrorLabels.json";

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
}

// ── mention 状态 ──────────────────────────────────────────────

interface MentionState {
  trigger: "" | "@" | "/";   // "" 表示未激活
  query: string;          // @ 或 / 之后的搜索文本
  range: Range | null;    // 触发字符前的选区快照
  items: MentionItem[];
  selectedIndex: number;
  position: { x: number; y: number; openUpward: boolean };
}

const MENTION_NONE: MentionState = {
  trigger: "",
  query: "",
  range: null,
  items: [],
  selectedIndex: 0,
  position: { x: 0, y: 0, openUpward: false },
};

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
        return { id: entry.name, label: entry.name, description: entry.description, icon: "skill" };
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
          return { id: dir ? `${dir}/${entry.name}` : entry.name, label: entry.name,
            description: entry.type === "dir" ? errorLabels.directoryLabel : "", icon: entry.type === "dir" ? "dir" : "file" };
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
}, ref) {
  const innerRef = useRef<HTMLDivElement>(null);
  useImperativeHandle(ref, () => innerRef.current!);
  const divRef = innerRef;
  const [isEmpty, setIsEmpty] = useState(!value);
  const [mention, setMention] = useState<MentionState>(MENTION_NONE);
  const [mentionError, setMentionError] = useState<{ trigger: string; query: string; message: string } | null>(null);
  const mentionLoadGeneration = useRef(0);
  const mentionRef = useRef<MentionState>(MENTION_NONE);
  mentionRef.current = mention;
  const loadTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // 组件挂载时预加载 agentspace 根目录和 skills 列表，让首次 @ 或 / 能立刻显示菜单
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
      setIsEmpty(!el.innerText?.trim() && !el.querySelector(".input-inline-image"));
      autoResize();
    }
  }, [value]);

  useEffect(() => {
    const el = divRef.current;
    if (!el) return;
    const ids = new Set(pendingImages.map((img) => img.id));
    el.querySelectorAll<HTMLSpanElement>(".input-inline-image").forEach((node) => {
      if (!ids.has(node.dataset.imageId || "")) {
        node.remove();
      }
    });
    setIsEmpty(!el.innerText?.trim() && !el.querySelector(".input-inline-image"));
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
    setIsEmpty(!el.innerText?.trim() && !el.querySelector(".input-inline-image") && !el.querySelector(".input-inline-audio"));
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
    setIsEmpty(!el.innerText?.trim() && !el.querySelector(".input-inline-image") && !el.querySelector(".input-inline-audio") && !el.querySelector(".input-inline-video"));
  }, [pendingVideos]);

  // 自动插入新的音频块到输入框
  useEffect(() => {
    const el = divRef.current;
    if (!el) return;
    
    for (const audio of pendingAudios) {
      // 检查是否已经存在
      const existing = el.querySelector(`[data-audio-id="${audio.id}"]`);
      if (existing) continue;
      
      // 创建音频元素
      const wrapper = document.createElement("span");
      wrapper.className = "input-inline-audio";
      wrapper.contentEditable = "false";
      wrapper.dataset.audioId = audio.id;
      wrapper.dataset.audioSrc = audio.dataUrl;
      wrapper.innerHTML = `<audio src="${audio.dataUrl}" controls></audio><button type="button" class="input-inline-remove">x</button>`;
      wrapper.querySelector(".input-inline-remove")?.addEventListener("click", () => {
        onRemoveAudio(audio.id);
        wrapper.remove();
        notifyChange();
        autoResize();
      });
      
      // 插入到输入框末尾
      el.appendChild(wrapper);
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

      const wrapper = document.createElement("span");
      wrapper.className = "input-inline-video";
      wrapper.contentEditable = "false";
      wrapper.dataset.videoId = video.id;
      wrapper.dataset.videoSrc = video.dataUrl;
      wrapper.innerHTML = `<video src="${video.dataUrl}" controls></video><button type="button" class="input-inline-remove">×</button>`;
      wrapper.querySelector(".input-inline-remove")?.addEventListener("click", () => {
        onRemoveVideo(video.id);
        wrapper.remove();
        notifyChange();
        autoResize();
      });

      el.appendChild(wrapper);
    }

    notifyChange();
    autoResize();
  }, [pendingVideos, onRemoveVideo]);

  const notifyChange = () => {
    const el = divRef.current;
    if (!el) return;
    const html = el.innerHTML;
    const text = el.innerText || "";
    setIsEmpty(!text.trim() && !el.querySelector(".input-inline-image"));
    onChange(html, text);
  };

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

  useEffect(() => {
    if (disabled) setMention(MENTION_NONE);
    else autoResize();
  }, [disabled, autoResize]);

  // ── mention 核心逻辑 ─────────────────────────────────────────

  // 检测光标前是否有未完成的 @ 或 / 触发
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

    // 查找最后一个 @，以及仅位于输入开头或空白之后的 /。
    // @ 后的 / 是路径分隔符（例如 @project/src/），不能被当作 /skill 触发符。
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
      setMention(MENTION_NONE);
      return;
    }

    const triggerChar = textBefore[triggerIdx] as "@" | "/";
    const query = textBefore.substring(triggerIdx + 1);

    // 触发字符和查询文本之间不能有空格或换行
    if (/[\s\n]/.test(query)) {
      setMention(MENTION_NONE);
      return;
    }

    // 计算菜单位置: 使用视口坐标 (position:fixed)，避免 absolute 超出视口时撑大页面
    const probeRange = document.createRange();
    probeRange.setStart(node, triggerIdx);
    probeRange.setEnd(node, triggerIdx + 1);
    const probeRect = probeRange.getBoundingClientRect();

    // 判断下方空间是否足够，不够则向上展开
    const spaceBelow = window.innerHeight - probeRect.bottom;
    const openUpward = spaceBelow < DIMENSIONS.MENU_MAX_HEIGHT && probeRect.top > DIMENSIONS.MENU_MAX_HEIGHT;
    const menuX = probeRect.left;
    const menuY = openUpward ? probeRect.top : probeRect.bottom;

    setMention({
      trigger: triggerChar,
      query,
      range: range.cloneRange(),
      items: [],
      selectedIndex: 0,
      position: { x: menuX, y: menuY, openUpward },
    });
  }, []);

  // debounce 加载菜单数据
  useEffect(() => {
    if (loadTimer.current) clearTimeout(loadTimer.current);
    const generation = ++mentionLoadGeneration.current;
    setMentionError(null);
    if (mention === MENTION_NONE) return;
    const trigger = mention.trigger;
    const query = mention.query;
    const owns = () => generation === mentionLoadGeneration.current
      && mentionRef.current.trigger === trigger && mentionRef.current.query === query;
    loadTimer.current = setTimeout(() => {
      void (async () => {
        try {
          const all = trigger === "/" ? await loadSkillItems() : await loadAgentspaceItems(query);
          const items = trigger === "/" && query ? all.filter((item) => item.label.toLowerCase().includes(query.toLowerCase())) : all;
          if (owns()) setMention((previous) => previous === MENTION_NONE ? previous : { ...previous, items, selectedIndex: 0 });
        } catch (error) {
          if (owns()) setMentionError({ trigger, query, message: `${errorLabels.mentionLoadFailed}: ${error instanceof Error ? error.message : errorLabels.requestFailed}` });
        }
      })();
    }, TIMING.INPUT_DEBOUNCE);
    return () => {
      mentionLoadGeneration.current += 1;
      if (loadTimer.current) clearTimeout(loadTimer.current);
    };
  }, [mention.trigger, mention.query]);

  // ── 插入 mention 标签 ─────────────────────────────────────────

  const insertMention = useCallback((item: MentionItem) => {
    const m = mentionRef.current;
    if (m === MENTION_NONE || !m.range) return;
    const el = divRef.current;
    if (!el) return;

    // 删除从触发字符到当前光标的内容
    const sel = window.getSelection();
    if (!sel) return;
    sel.removeAllRanges();
    sel.addRange(m.range);

    // 扩展选区到触发字符前
    const delRange = document.createRange();
    delRange.setStart(m.range.startContainer, m.range.startOffset - (m.trigger.length + m.query.length));
    delRange.setEnd(m.range.startContainer, m.range.startOffset);
    delRange.deleteContents();

    // 目录选择用于继续导航：保留 @ 路径文本并追加 /，让菜单立即查询子目录。
    // 目录不生成不可编辑 chip，鼠标点击、Tab 和 Enter 都不会结束输入。
    if (m.trigger === "@" && item.icon === "dir") {
      const directoryText = document.createTextNode(`@${item.id}/`);
      delRange.insertNode(directoryText);
      delRange.setStartAfter(directoryText);
      delRange.collapse(true);
      sel.removeAllRanges();
      sel.addRange(delRange);
      notifyChange();
      autoResize();
      detectMention();
      return;
    }

    // 构建标签文本
    const tagText = m.trigger === "@"
      ? `@ws:${item.id}`
      : `/skill:${item.id}`;

    // 创建不可编辑的 chip 节点
    const chip = document.createElement("span");
    chip.className = "input-mention-chip";
    chip.contentEditable = "false";
    chip.dataset.mentionType = m.trigger === "@" ? "file" : "skill";
    chip.dataset.mentionValue = item.id;
    chip.textContent = tagText;
    // 末尾加一个空格方便继续输入
    const space = document.createTextNode("\u00A0");

    // 插入 chip + 空格
    delRange.insertNode(chip);
    delRange.setStartAfter(chip);
    delRange.collapse(true);
    delRange.insertNode(space);
    delRange.setStartAfter(space);
    delRange.collapse(true);
    sel.removeAllRanges();
    sel.addRange(delRange);

    setMention(MENTION_NONE);
    notifyChange();
    autoResize();
  }, []);

  // ── 事件处理 ─────────────────────────────────────────────────

  const handleInput = () => {
    notifyChange();
    autoResize();
    detectMention();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled || e.nativeEvent.isComposing) return;
    const m = mentionRef.current;
    const mentionActive = m !== MENTION_NONE;
    const menuOpen = mentionActive && m.items.length > 0;

    // 目录选择后重新加载子目录期间，候选项会暂时为空。
    // 仍需拦截 Enter/Tab，避免落入普通 Enter 发送逻辑或切走输入焦点。
    if (mentionActive && (e.key === "Enter" || e.key === "Tab")) {
      e.preventDefault();
      if (menuOpen && m.items[m.selectedIndex]) {
        insertMention(m.items[m.selectedIndex]);
      }
      return;
    }

    if (menuOpen) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setMention((prev) =>
          prev === MENTION_NONE
            ? prev
            : { ...prev, selectedIndex: (prev.selectedIndex + 1) % prev.items.length },
        );
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setMention((prev) =>
          prev === MENTION_NONE
            ? prev
            : { ...prev, selectedIndex: (prev.selectedIndex - 1 + prev.items.length) % prev.items.length },
        );
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setMention(MENTION_NONE);
        return;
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
    if (native.inputType === "deleteContentBackward") {
      const sel = window.getSelection();
      if (!sel || !sel.rangeCount) return;
      const range = sel.getRangeAt(0);
      if (range.startOffset === 0) {
        const prev = range.startContainer.previousSibling as HTMLElement | null;
        if (prev?.classList?.contains("input-mention-chip")) {
          e.preventDefault();
          prev.remove();
          notifyChange();
          autoResize();
        }
      }
    }
  };

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    const removeBtn = target.closest(".input-inline-remove") as HTMLButtonElement | null;
    if (removeBtn) {
      const imgWrapper = removeBtn.closest(".input-inline-image") as HTMLSpanElement | null;
      if (imgWrapper) {
        const id = imgWrapper.dataset.imageId;
        if (id) onRemoveImage(id);
        imgWrapper.remove();
        e.preventDefault();
        notifyChange();
        autoResize();
        return;
      }
      const audioWrapper = removeBtn.closest(".input-inline-audio") as HTMLSpanElement | null;
      if (audioWrapper) {
        const id = audioWrapper.dataset.audioId;
        if (id) onRemoveAudio(id);
        audioWrapper.remove();
        e.preventDefault();
        notifyChange();
        autoResize();
        return;
      }
    }
    if (!target.closest(".mention-menu")) {
      // onBlur 会处理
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
        const wrapper = document.createElement("span");
        wrapper.className = "input-inline-audio";
        wrapper.contentEditable = "false";
        wrapper.dataset.audioId = id;
        wrapper.dataset.audioSrc = dataUrl;
        wrapper.innerHTML = `<audio src="${dataUrl}" controls></audio><button type="button" class="input-inline-remove">x</button>`;
        wrapper.querySelector(".input-inline-remove")?.addEventListener("click", () => {
          onRemoveAudio(id);
          wrapper.remove();
          notifyChange();
          autoResize();
        });
        insertNodeAtCursor(wrapper);
      }
      for (const file of videoFiles) {
        const result = await onPasteVideo(file);
        if (!result) continue;
        const { id, dataUrl } = result;
        const wrapper = document.createElement("span");
        wrapper.className = "input-inline-video";
        wrapper.contentEditable = "false";
        wrapper.dataset.videoId = id;
        wrapper.dataset.videoSrc = dataUrl;
        wrapper.innerHTML = `<video src="${dataUrl}" controls></video><button type="button" class="input-inline-remove">×</button>`;
        wrapper.querySelector(".input-inline-remove")?.addEventListener("click", () => {
          onRemoveVideo(id);
          wrapper.remove();
          notifyChange();
          autoResize();
        });
        insertNodeAtCursor(wrapper);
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

  const menuOpen = !disabled && mention !== MENTION_NONE && mention.items.length > 0;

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
      {mention !== MENTION_NONE && mentionError?.trigger === mention.trigger && mentionError.query === mention.query && (
        <div role="status" className="tag-editor-error">{mentionError.message}</div>
      )}
      {menuOpen && (
        <MentionMenu
          items={mention.items}
          selectedIndex={mention.selectedIndex}
          onSelect={insertMention}
          position={mention.position}
        />
      )}
      {isEmpty && placeholder && (
        <div className="rich-input-placeholder">{placeholder}</div>
      )}
    </div>
  );
});

export default RichInput;