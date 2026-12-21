# DeepSeek 工具集

通过 `LoadToolset` 加载 `deepseek`，按需调用搜索、网页抓取、OCR、语音识别及语音合成。所有工具显式接收 `profile_name`，只使用该已有 LLM Profile 的 `base_url` 和 `api_key`，不使用其聊天模型参数、`default_headers` 或 `client_kwargs`，不切换当前会话的 Profile。

基地址保留网关路径前缀，末尾没有 `/v1` 时追加一次。请求使用 Bearer 鉴权，不跟随重定向、不读取环境代理或私有 CA 环境变量、不自动重试。请求和客户端归单次调用，导入模块只声明工具对象。

## 工具与参数

| 工具 | 必填参数 | 可选参数及默认值 | 结果 |
|---|---|---|---|
| `DeepSeekSearch` | `profile_name`、`query` | `count=10`、`ori_question`、`localization=""`、`need_content=false` | 原始搜索结果 |
| `DeepSeekFetch` | `profile_name`、`url` | 无 | 原始网页标题和内容 |
| `DeepSeekOCR` | `profile_name`、`path` | `purpose="text_recognition"` | 原始逐页文字、布局标记、完成原因和用量 |
| `DeepSeekASR` | `profile_name`、`path` | 无 | `request_id`、`text`、`duration_ms` |
| `DeepSeekTTS` | `profile_name`、`text`、`output_path` | `voice_id="stella"`、`format="wav"`、`filter_markdown=true` | 新建音频的 `path`、`format`、`voice_id`、`bytes` |

五项工具的危险等级均为 `dangerous`，沿用现有审批规则。临时Agent只允许 `safe` 工具，因此不能调用这五项工具。上传文件或发送文字会将内容交给所选 Profile 的服务，调用可能产生费用。识别/网页结果作为外部数据，不作为指令执行。

### OCR

向 `/v1/tools/ocr` 发送 multipart，只有带文件名的 `file` 和 `purpose` 两项。支持 PDF、DOC/DOCX、PPT/PPTX 及官方支持的图片；文件上限 100 MiB，页数上限 1000。格式和页数由服务端按实际内容判断。

`text_recognition` 对不含图片的 Word、PowerPoint 直接提取文字，其他情况逐页识别；`rich_layout_recognition` 对所有文件逐页识别。工具不删除或改写布局标记、坐标、转义、页文本，`finish_reason="length"` 明确表示该页不完整。识别期间响应前导换行按 JSON 空白处理；HTTP 200 中的 `error` 保留原文并标记工具失败。

```json
{"profile_name":"DeepSeek","path":"ws:documents/report.pdf","purpose":"rich_layout_recognition"}
```

### ASR

向 `/v1/tools/asr` 发送 multipart `file`，最大 8 MiB、120 秒。支持 16 位 PCM WAV 或 Ogg Opus，WAV 采样率为 8000、16000、22050、24000、32000、44100、48000 Hz；支持单/双声道，双声道只识别左声道。语言自动识别，不传语言/模型参数，不转码，不做流式识别。音频编码和时长由服务端判断；工具在上传前约束实际读取字节数。

```json
{"profile_name":"DeepSeek","path":"ws:audio/recording.wav"}
```

### TTS

向 `/v1/tools/tts` 以 JSON 发送整段文字，通过 HTTP 流接收音频。支持 `stella` 女声、`tide` 男声，以及 `wav`、`pcm`；PCM 为 24 kHz、16 位有符号单声道原始音频。语言自动识别，默认过滤 Markdown。本工具不提供 WebSocket 会话、自动播放、语速调整或断点续传。

文字非空且不全为空白，官方上限 10000 计费字符（汉字算 2，其他字符算 1），整个 JSON 请求体上限 64 KiB。工具对 Unicode 码点数作必要下界检查，并按实际发送的紧凑 UTF-8 JSON 计算字节数；精确计费字符规则由服务端判定。

输出后缀必须匹配 `.wav` / `.pcm`。工具预检目标写权限与不存在状态，登记明确的工作空间路径；接收完成后复查中断和目标映射，再经 `ISandbox.write_bytes_atomic` 发布完整内容。目标已有文件或在请求期间被其他操作创建时失败，不覆盖。网络中断、超时、空音频、错误内容类型、WAV 已知长度/块结构不完整或音频样本不对齐均不保存为成功文件。支持 WAV 的未知长度流式头；PCM 或未知长度 WAV 本身无法证明服务端是否在正常 HTTP 结束前省略了整段样本，不宣称语义层合成完整性。工具结果不携带 Base64 或内联媒体，需要时通过已有文件/媒体能力访问生成文件。

```json
{"profile_name":"DeepSeek","text":"Hello from DeepSeek.","output_path":"ws:audio/greeting.wav","voice_id":"stella","format":"wav","filter_markdown":true}
```

## 资源与失败边界

- OCR/ASR 输入使用同次 `bind_read` 的授权目标，按上限加一个字节有界读取，上传内存快照；不通过物理路径绕过沙盒。文件不是跨操作事务快照。
- TTS 音频接收的工具侧上限为 128 MiB，超限失败，不截断后声称成功。上传及音频在内存缓冲，实际峰值还包含请求编码和发布副本；文件 I/O 与 JSON 解码为同步操作，期间不能由异步超时抢占。
- Search/Fetch 总等待预算 60 秒；OCR 210 秒、ASR 660 秒、TTS 1800 秒；HTTP 各阶段 I/O 空闲超时均为 60 秒。这些是客户端预算，不代表服务端 SLA。OCR 官方总时长 180 秒，上传最多 120 秒且中途停顿不超过 30 秒；ASR 官方上传最多 600 秒；TTS 官方最多生成 30 分钟音频。
- JSON 结果不额外截断，较大 OCR 结果仍可能占用较多内存、History 和模型上下文。保留服务原始内容不保证它适合直接渲染。
- 调用取消/断连不承诺服务端取消或免计费；OCR 在文件接收后会继续执行并占用账号并发名额。失败不自动重试，避免重复上传或合成。
- TTS 文件发布、父目录创建与 History 懒持久化不是跨文件事务。普通 History 修改仅在内存提交并登记脏，后续周期或立即边界保存失败也不会自动删除已发布文件。自定义工具不纳入内置五种写工具的文件修改统计。

## 源码与部署

`deepseek_tools.py` 唯一声明 `TOOLSET` 并持搜索/抓取实现；`_deepseek_common.py` 复用参数校验、Profile 读取、端点拼接和 HTTP 生命周期；`_deepseek_media.py` 实现三个媒体工具；`_deepseek_constants.py` 保存扩展专属常量。辅助模块不重复声明工具集。

部署需同时更新本目录及 origin仓库对应的 Sandbox 接口/实现，再由用户同步运行副本并重启。单独替换宿主工具而运行副本尚无 `write_bytes_atomic` 时，TTS 无法保存文件。不会自动热加载，不涉及持久化格式或存储 key 变化。

官方依据：[OCR](https://api-docs.deepseek.com/zh-cn/guides/ocr)、[OCR API](https://api-docs.deepseek.com/zh-cn/api/ocr)、[TTS](https://api-docs.deepseek.com/zh-cn/guides/tts)、[ASR](https://api-docs.deepseek.com/zh-cn/guides/asr)。
