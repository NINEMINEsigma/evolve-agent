# MiMo 工具集

在 Evolve Agent 的「模型配置」中保存一个 MiMo LLM Profile，例如 `MiMo`。工具按 `profile_name` 读取该 Profile 的 `base_url` 和 `api_key`，使用固定的语音模型 ID。Base URL 使用 OpenAI 兼容协议，调用时追加 `/chat/completions`。网关路径前缀会保留，末尾省略 `/v1` 时自动补齐。请求使用 Bearer 鉴权。Profile 的聊天模型参数、`default_headers` 和 `client_kwargs` 不参与语音调用。

| 计费方式 | Base URL | API Key |
|---|---|---|
| Token Plan | 控制台提供的 OpenAI 兼容地址，例如中国集群 `https://token-plan-cn.xiaomimimo.com/v1` | 对应订阅的 `tp-…` 或 `ttp-…` |
| 按量付费 | `https://api.xiaomimimo.com/v1` | 开放平台的 `sk-…` |

Token Plan 的额度用于小米规定的编程工具和场景。普通按量凭证与订阅凭证各自对应表中的地址。工具使用所选 Profile 的连接信息，调用可能消耗订阅额度或产生按量费用。官方说明见 [Token Plan 快速接入](https://mimo.mi.com/docs/zh-CN/tokenplan/Token%20Plan/quick-access)和[套餐使用](https://mimo.mi.com/docs/zh-CN/tokenplan/Token%20Plan/subscription)。

Evolve Agent 启动时自动发现该工具集。在会话中调用 `LoadToolset` 并传入 `{"names":["mimo"]}`。工具在后续模型请求中按会话及 Agent 的既有可见性和审批规则提供。四项工具的危险等级均为 `dangerous`。临时Agent只允许 `safe` 工具，因此不能调用这四项工具。

## 工具与参数

| 工具 | 模型 | `profile_name` 之外的必填参数 | 可选参数 |
|---|---|---|---|
| `MiMoASR` | `mimo-v2.5-asr` | `path` | `language="auto"`，也可用 `zh`、`en` |
| `MiMoTTS` | `mimo-v2.5-tts` | `text`、`output_path` | `voice_id="mimo_default"`、`style`、`format="wav"` |
| `MiMoVoiceClone` | `mimo-v2.5-tts-voiceclone` | `reference_path`、`text`、`output_path` | `style`、`format="wav"` |
| `MiMoVoiceDesign` | `mimo-v2.5-tts-voicedesign` | `voice_description`、`output_path`，默认还需 `text` | `format="wav"`、`optimize_text_preview=false` |

- ASR 和音色克隆读取沙盒中的 WAV 或 MP3。文件将以 Base64 上传，上限为 10,000,000 字节 Base64，对应最多 7,500,000 字节原始音频。音频编码由服务端判断。ASR 返回 `text` 和 `finish_reason`，`length` 表示转写不完整。
- 预置音色可选 `mimo_default`、`冰糖`、`茉莉`、`苏打`、`白桦`、`Mia`、`Chloe`、`Milo`、`Dean`。`style` 用来描述语气、语速等发音方式。`text` 支持 MiMo 的内联语音标签。
- `MiMoVoiceDesign` 的 `optimize_text_preview` 设为 `true` 时，MiMo 会润色用户提供的 `text`，也可以在省略 `text` 时自动生成。服务返回 `final_text_preview` 时，工具会将其与文件信息一并返回。
- 合成输出支持 `wav`、`mp3`、`pcm16`，后缀分别为 `.wav`、`.mp3`、`.pcm` 或 `.pcm16`，其中 PCM16 为原始音频。工具返回 `path`、`format`、`bytes`、`model` 和 `finish_reason`，并附上服务提供的请求 ID 和用量。音频保存在指定的新文件中。

```json
{"profile_name":"MiMo","path":"ws:audio/recording.wav","language":"zh"}
```

```json
{"profile_name":"MiMo","text":"你好，欢迎收听。","output_path":"ws:audio/greeting.wav","voice_id":"冰糖"}
```

```json
{"profile_name":"MiMo","reference_path":"ws:audio/reference.mp3","text":"接下来是本期节目。","output_path":"ws:audio/cloned.wav"}
```

```json
{"profile_name":"MiMo","voice_description":"沉稳自然的普通话纪录片旁白","text":"晨光从山脊后升起。","output_path":"ws:audio/narrator.mp3","format":"mp3"}
```

## 文件与请求

工具使用非流式 API。输入读取经沙盒绑定授权目标，输出先检查写权限和目标是否存在。收到完整响应后，工具检查完成原因、Base64 和基础音频格式，再复查中断状态和目标映射，最后通过 `ISandbox.write_bytes_atomic` 发布文件。合成结果被截断、响应失败或目标发生冲突时，工具报告失败，既有文件不会被覆盖。

单次 HTTP 请求预算为 300 秒，连接预算为 10 秒。响应 JSON 最多 48 MiB，解码后音频最多 32 MiB。工具按调用创建和关闭客户端，禁用重定向、环境代理和自动重试。取消本地等待不保证服务端取消。音频和响应在内存中缓冲，音频文件发布与 History 提交分别发生。

部署时将本目录置于宿主 `custom_tools/` 下，并使用已提供二进制原子发布接口的运行版本。重启 Evolve Agent 后生效。

官方接口见 [MiMo ASR](https://mimo.mi.com/docs/zh-CN/api/audio/Speech-Recognition)和 [MiMo TTS 系列](https://mimo.mi.com/docs/zh-CN/api/audio/tts-post)。
