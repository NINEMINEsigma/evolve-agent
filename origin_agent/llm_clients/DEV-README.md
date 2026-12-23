# 内置 LLM 客户端

factory 按已有 Profile 标识选择 origin 仓库中的 Chat Completions、Responses、Anthropic 或 LMStudio 实现，按需导入 SDK。abstract/llm 定义客户端契约、请求上下文接口与空响应重试。system/llm_clients 负责 SDK 生命周期。

每次 chat/chat_stream 的首个业务实参都是 History。Loop 提供本次身份、角色材料、工具权限和媒体处置能力。AgentHistoryContext 在首次准备时收集系统段落和钩子，选择该角色可见的消息，处理媒体和末用户后缀，清理视图中的孤立调用。已准备视图由单次逻辑请求复用。Responses 和 Anthropic 在预处理和正式请求时使用同一个客户端提供的回复来源，确保对原始正文与展示覆盖的选择一致；Chat Completions 与 LMStudio 继续按通用正文准备视图。主 Agent 和普通子会话的工具目录按各自请求的角色名筛选 Agent 级 MCP，不从会话共享的工具集加载意图推断权限。临时 Agent 无 system 段，仍使用按本角色生成的工具定义及加载说明。辅助请求构造自己的小型 History。message_view 与各协议编码器负责角色修饰、消息拼装、工具关联与 SDK 参数。模型响应正文和有序回复部件由模型拥有；路由标签仅旁路解析，不得在客户端、投影或提交阶段清洗、删除或改写。

固定和动态上下文扩展块都随 History 保存。`message_view` 在原有角色可见性和末用户消息条件下将这些块投影为文本，保留原标签及拼接顺序；`AgentHistoryContext` 中 mode=multi（统一主会话参与者）不附带动态后缀，子会话（child/task）按原规则处理。辅助标题、标签和摘要的纯正文投影不附加后缀。

`MediaRequestPlan` 持有单次请求的隔离媒体视图、能力检查和并发描述任务。普通子会话与临时 Agent 使用实例固定配置，同样处理用户、工具与嵌入媒体。普通编码路径观察实际进入正文的媒体字典，不发送实例 ID；原生回复回放中的非法媒体在探测或置换前拒绝。已成功描述按身份提交，不改原始块或所选策略。

每次构造提交给 SDK 的正文按紧凑 JSON 的 UTF-8 字节数计量，包含系统段、正文、工具、回放、续传及生成参数；不计头、传输帧、SDK 隐式变换或 URL 所指资源。显式不转发保留原件，不支持则报错；固定转发使用可信描述、引用模型或占位。自动媒体先按能力处理，支持原样发送的才是预算候选。完整候选超过 20 MiB 时，按实际发送顺序从最新向旧保留不超过 10 MiB 的连续自动媒体后缀，遇首个不能容纳的整块就停止。两种显式策略不占 10 MiB；被裁自动块转描述，业务不可用则占位。20 MiB 不是最终请求的硬上限；最终正文再计量，不重复裁减。无会话上下文的辅助请求、能力探针、描述和 ReadForward 只计量，不裁减。

首次流正文在主会话流空闲计时前准备好。未变化的重发复用正文；实际改变正文的续传从本次固定候选视图重新计量，并应用当次裁减，不从上次已裁减的视图继续裁。续传保留既有回放、工具配对及流清理边界。

History A1V2 的普通消息以正式块列表保存。`message_view` 将空列表投影为 `""`，将单个 `TextBlock` 投影为字符串并执行模板替换。多块正文、媒体和结构化数据沿块列表路径处理；mod 固着器从用户消息的上下文扩展投影，工具结果的独立投影不折叠。

助手回复以有序的 `ReplyPart` 保存正文、推理和 `ReplyToolCallPart`。`ReasoningPart` 保留推理正文、摘要、密文及签名，工具调用部件持有本地调用 ID、名称和参数。内置客户端只消费当前 `History` 和消息后响应类型；v1～v3 只在 History 读取时迁移。客户端依据来源标识和角色判断能否回放原生回复；跨来源只使用可见正文与正式本地调用和结果。

来源标识由协议和 Profile 名称、端点、模型的摘要组成。普通回复直接从各部件投影正文；当前版本可用 `presentation` 覆盖展示正文，而同来源原生回放仍读取原始部件。重新编辑正文会使旧签名回放失效，仍可显示原有的可读推理。

Responses 编解码器重建有序 output/input 项及 encrypted_content。Profile 显式启用推理深度时，流式与非流式请求都发送 `reasoning.summary="auto"`。流式摘要增量进入前端思考区，按输出项内的摘要段落保留顺序并以摘要思考链展示；完成回复中的摘要保存到 `ReasoningPart.summary`，重新打开会话时由 `reply_parts` 恢复各摘要段落。Anthropic 编解码器按顺序回传 thinking/signature、redacted_thinking/data 及工具使用块。Chat Completions 端点提供 reasoning_details 时，客户端保存 text、summary、encrypted 的顺序、索引和凭据；只返回普通 reasoning_content 的端点沿纯文本路径。凭据只按端点实际提供的内容保存。部分签名不用于伪续传。

Chat Completions 与 LMStudio 仍用 SDK 参数片段组装完整调用；前端展示从取得调用 ID 时开始，不补发先到的片段。这两个客户端及 Responses 在调用 ID 尚未确定时，通过内部 `StreamChunk.unbound_tool_delta` 传递先到的工具名或参数片段，仅用于输出速度计时，不用于展示、绑定或执行。流式请求中的 SDK HTTP 状态错误由客户端直接抛出 `LLMAPIStatusError`，保留原始 SDK 异常链。从已解包或带 `error` 包装的结构化响应中提取短标识符（请求 ID、错误类型和错误码），并保留非空字符串 `message` 和 `param`。`param` 可以是字段名，也可以是完整的参数拒绝原因。Chat Completions 和 Anthropic 的流式路径不把最终失败转换成文本块，不改变重试次数和退避；非重试 HTTP 错误（如 400）立即抛出，其他最终失败保留原异常。Anthropic 的非流式入口回退到流式收集时，原样传递流抛出的异常。

Chat Completions 流式工具参数出现 JSON 语法错误并导致请求失败时，在原始解析异常上附加诊断，随现有流失败异常堆栈记录。诊断包含调用索引、本次请求声明过的工具名（未声明则用占位）、结束原因（缺失为 `None`，未识别则用占位）、拼接参数字符数、非空参数片段数，以及从 0 开始的 JSON 字符偏移。不记录参数正文或原始片段，不改变异常类型、流重试、工具执行或前端错误文本。

## Responses 协议

内置 responses_client 使用 AsyncOpenAI 的 responses.create。Agent 轮次将本地函数列表传入 tools。省略工具列表的标题、审批、摘要和媒体请求保持无工具。请求发送显式配置的 reasoning.effort，在空值或 none 时附上配置的 temperature。JSON 输出模式映射到 text.format。SDK 状态错误保留原错误与状态码。客户端解析 message、reasoning 和 function_call，遇到未知输出项即报告类型。

1. 以当前 Profile、角色、可见 History 构造 input。常规 Responses 请求使用 `store=false` 并请求 `reasoning.encrypted_content`。同一角色、配置名、端点和模型回放原生输出顺序。其他角色或模型沿既有可见性和正文规则投影。配置与会话均不依赖远端 response ID。
2. 普通消息复用角色修饰、后缀与工具结果的嵌入内容规则。通用编码中，助手正文投影为空字符串且有本地调用时，只发送函数调用项，不追加独立的空消息项；同来源的原生回放仍按原生项及其顺序发送。图片映射到 input_image，无法表达的音视频抛出 UnsupportedModalityError。本地函数使用扁平 schema，已有可选参数保持可选。强制调用工具使用 tool_choice=required。
3. 流中的文本和推理按 output_index 展示。本地函数的展示增量只在输出位置已有调用 ID 时发送；无法关联的展示片段略过，不暂存或补发，完整参数仍取自原生完成输出。output_item.done 按 output_index 收集，遇到 response.completed 才结算。完整终态核对身份并补入 done 携带的加密推理。终态的 output 省略、为 null 或为空数组时，按从 0 开始的连续索引恢复已完成项，缺号时报告首个缺失位置。若没有已完成项，显式空数组表示空输出，省略或 null 则报告终态缺少输出。摘要按输出项 ID、输出位置和摘要位置归并，快照缺少的片段由完成事件或已收到的增量补入。同一片段有冲突时报告位置。消息 phase、引用和摘要随 History 保存。流关闭后交付完整结果，只有自然结束且实际收到 usage 才统计用量。非流式入口使用同一个终态解析器。
4. 项目本地函数按 call_id 关联。Loop 截取接受批次，保存 assistant 和原生输出项，再审批/执行并提交正式 ToolResultMessage。下次 input 在对应位置展开放行的 function_call，随后以同一个 call_id 发送 function_call_output。

   带工具循环的请求若收到格式完整、名称却未在本轮本地函数表声明的 function_call，客户端为该调用标记拒绝原因。接受前缀内的拒绝项按原 call_id 提交失败结果，审批、执行和 after 均跳过，模型在正常续轮可见该错误；同批其他调用继续按既有规则处理。无工具请求意外收到调用、缺少调用身份、参数损坏或重复 call_id 仍属于响应错误。
5. 修改 assistant 正文时清除旧原生回放。删除本地结果、截断批次、重启清理未配对调用时同步移除对应原生位置；单纯调整可见性保持原生记录。压缩、重新生成和旋转均从实际保留的 History 重建。断流、失败/不完整终态、非法函数参数和 SDK 错误均走请求错误边界。已展示的片段不会触发本地执行或自动续传。

Responses 客户端的 SDK 重试默认关闭。显式 client_kwargs.max_retries 交由 SDK 处理。
