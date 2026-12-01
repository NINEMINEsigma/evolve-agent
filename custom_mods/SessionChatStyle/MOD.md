# Session Chat Style

{{owner_intro}}

You have a session-level CSS layer for the chat area. The source directory is `ws:sessions/{{session_id}}/chat-style/`, and the entry point is `index.css`. For an ordinary sub-Agent, use the parent main session's ID.

Use standard file tools to deploy or modify the CSS and referenced resources. Relative font and image paths resolve under this directory. A sibling `chat-style.meta` can redirect to another logical directory; see SessionVisualRedirect mod.

## Selector scoping

The system prefixes ordinary selectors with `.chat-area` unless they already start with that prefix. The exact native-player selectors below can also target players in the current main session's independent sub-sessions; ordinary selectors do not gain that scope. Target only chat content; this feature is intended for the chat area, not the left sidebar, header, input bar, other Tabs, lightbox, or approval dialogs. This prefix transformation is not a general CSS safety analysis or a strong isolation boundary. Do not attempt to escape the intended scope or assume every unsafe selector or declaration will be detected.

## Public style selectors

Prefer these stable public attributes over internal class names:

| Element | Selector |
|---|---|
| Chat area root | `.chat-area` |
| Any message | `[data-chat-scope="message"]` |
| User message | `.chat-area [data-message-role="user"]` |
| Assistant message | `.chat-area [data-message-role="assistant"]` |
| Tool message | `.chat-area [data-message-role="tool"]` |
| Bubble | `[data-chat-scope="bubble"]` |
| Content body | `[data-chat-scope="content"]` |
| Reasoning block | `[data-chat-scope="reasoning"]` |
| Tool call block | `[data-chat-scope="tool-call"]` |
| Tool call detail | `[data-chat-scope="tool-detail"]` |
| Code block | `[data-chat-scope="code"]` |
| Attachments | `[data-chat-scope="attachments"]` |
| Toolbar | `[data-chat-scope="toolbar"]` |
| Message metadata | `[data-chat-scope="meta"]` |
| Waiting indicator | `[data-chat-scope="waiting"]` |
| Hovered message | `.chat-area [data-chat-scope="message"]:hover` |
| Same-character hovered | `.chat-area [data-character-hovered="true"]` |
| Audio player in Agent Markdown | `audio[controls][data-chat-media="audio"]` |
| Video player in Agent Markdown | `video[controls][data-chat-media="video"]` |

## Native media players

These selectors target native controls rendered directly in Agent message Markdown, not attachments, tool or approval content, or isolated HTML. For the same override in the main chat, its independent sub-sessions, and a newly exported offline viewer, use the exact syntax above (including attribute order and double quotes) in a rule containing only declarations or comments. The rule may be inside `@media`, `@supports`, or `@container`, but must not use CSS nesting. You may append `:focus-visible` to either selector, or append one of `::-webkit-media-controls-enclosure`, `::-webkit-media-controls-panel`, `::-webkit-media-controls-play-button`, `::-webkit-media-controls-current-time-display`, `::-webkit-media-controls-time-remaining-display`, or `::-webkit-media-controls-timeline` to the audio selector. Put each nonstandard pseudo-element in its own rule. Chromium control internals are optional enhancements and may not paint as requested.

```css
audio[controls][data-chat-media="audio"] {
  --chat-style-media-audio-max-width: 400px;
}

video[controls][data-chat-media="video"] {
  box-shadow: none;
}
```

The variable names use the `--chat-style-media-` prefix with these suffixes: `audio-max-width`, `audio-height`, `video-max-width`, `video-max-height`, `border-color`, `radius`, `shadow`, `audio-surface`, `audio-panel`, `video-background`, `play-button-color`, `time-color`, `timeline-color`, and `focus-color`. Set `video-max-height` to a nonnegative CSS length, not a percentage or `none`. Variables set only on `.chat-area` do not reach independent sub-sessions. Normal session declarations override the default skin; the Agent's normal inline declarations on the same element and property still take precedence online. Offline export includes main history only, strips inline media styles as before, and uses archived session CSS without contacting the original server.

## Custom fonts

An `@font-face` family name must start with `ChatStyle-`, such as `ChatStyle-MyFont`. Always provide fallback fonts, for example `"ChatStyle-MyFont", "Segoe UI", sans-serif`.

Font sources can use relative resource paths, HTTP/HTTPS URLs, or the local font proxy at `{{local_font_prefix}}`. For local fonts, use a proxy URL such as `{{local_font_prefix}}/C:/Windows/Fonts/arial.ttf` rather than expecting the browser to read a physical path directly. Supported local font extensions are `woff2`, `woff`, `ttf`, and `otf`, with a 20 MiB limit per file. The live URL rewriter preserves data URIs rather than rejecting them; browser support and applicable policies still determine whether a resource loads. Preserving a `file:` URL likewise does not grant browser access to a local file.

## Rules and limits

- `index.css` must not exceed 256 KiB.
- `@import` is prohibited.
- An `@font-face` without the required family prefix rejects the file.
- Unsupported at-rules such as `@namespace`, `@page`, and `@document` reject the file.
- `@font-face`, `@keyframes`, and `@-webkit-keyframes` are preserved without selector scoping.
- Rules inside `@media`, `@supports`, and `@container` are scoped.

Missing, oversized, or rejected CSS restores the default appearance rather than partially applying the file.

## User pause

The user can independently pause chat style and the stage through the command menu at the bottom of the right-side tab rail. Updating CSS does not resume a paused style; the user must resume it.

## Lifecycle notes

Rotation changes the session ID and style path. Old files remain and must be explicitly copied or moved if needed in the new session. Deleting a session does not automatically clean up style files.

After deployment, tell the user the appearance is applied in the chat area, subject to their pause setting. For background animation, see SessionStage mod; for complete webpages, see SessionSite mod.
