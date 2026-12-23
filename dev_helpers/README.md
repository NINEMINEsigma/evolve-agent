# dev_helpers/ — 开发辅助代码

本目录服务于开发者与开发助手AI，不属于 origin仓库，不会派生到运行时仓库。脚本可配置导入路径，复用 origin仓库数据模型与无启动副作用的库接口，以及只读 third库；这与直接启动 origin仓库应用不同，不允许导入/执行 `run.py`、`config.py`、应用入口或创建 Application，也不读取运行时仓库代码。导入依赖前禁写Python字节码，避免在源码目录生成 `__pycache__`。

## 函数签名重排

`reformat_signatures.py` 对 `origin_agent/` 全部 Python 源码执行一次性格式化：凡形参（含 `self`）达到 3 个的函数签名，改为每参数一行、右括号悬空缩进的风格（样板见 `origin_agent/system/session_visual_resources.py` 的 `get_state`）。签名内的行内注释、参数前的独立注释行、裸 `*` / `/` 分隔符均原位保留；重排后逐文件用 `ast.parse()` 自检，解析失败则跳过该文件不写回。命令（`--dry-run` 只报告不写入）：

```powershell
python dev_helpers/reformat_signatures.py --dry-run
python dev_helpers/reformat_signatures.py
```

脚本只重排函数头，不改函数体；已核对 123 个文件、688 处签名重排前后 AST（忽略行号）完全一致。该脚本不导入项目模块、不启动应用。

## History辅助读取

`read_history.py` 复用 `decode_history_snapshot` 读取指定的受信任存档。还原正式 History 后按有序 parts 展示消息，密文和签名只显示长度，媒体保留占位符。`--resource-session-id` 可为旧格式的 mod 归属判定指定主会话 ID；省略时不猜测归属。依赖项目现有 Python 环境（含 Pydantic）。

内存转换之后，占位投影不修改正式History或媒体块；磁盘始终不写入，也不调用配对清理。占位符只出现在新生成的输出字典中，该字典不能回写历史。`load_history()` 返回正式History，其媒体仍是原载荷，不要直接打印返回模型；应调用 `build_view()` 或命令行。

开发助手AI应先读取摘要，再按消息索引读取小范围正文，避免直接读取原始 `history.es`。以下命令在仓库根目录执行，也可以使用脚本的绝对路径从其他目录执行：

```powershell
python dev_helpers/read_history.py --session cc5108dd59ca --summary
python dev_helpers/read_history.py --session cc5108dd59ca --start 8 --limit 1
python dev_helpers/read_history.py --session cc5108dd59ca --start 17 --limit 1
```

`--session` 是精确的会话目录名，不扫描目录、不猜测前缀；默认会话根为相对于脚本位置的 `workspace/sessions/`，与当前命令目录无关。自定义部署可通过 `--sessions-root` 指定会话根，或通过 `--path` 指定主会话/子会话/备份的单个文件：

```powershell
python dev_helpers/read_history.py --path "D:\__TEMP__\evolve-agent\workspace\sessions\cc5108dd59ca\history.es" --summary
```

### 输出约定

- easysave 负责还原共享引用、容器和枚举；项目类型映射负责稳定名解析。输出复用 `type_format()`，保留消息、块的 `__type`、磁盘消息顺序和未配对调用。最后一条用户消息的索引由 `messages` 推导，不是独立持久字段。
- `ImageBlock.image_url`、`VideoBlock.video_url`、`AudioBlock.data` 均替换为占位对象，包括媒体类型、编码、MIME类型及原载荷字符数；普通远程媒体URL同样不输出。`media_id`、来源、工具关联、发送策略 `media_policy`、可信描述标记及文字描述仍保留。
- 普通文本中的内联 data URL 也替换为短标记。它不是通用秘密脱敏器：任意文本/字典中的无前缀Base64、密钥和用户正文不保证被识别，输出仍可能含敏感信息。
- `media_counts` / `media_inventory` 描述整份 History 的媒体块出现位置，不按 URL 或内容去重，不输出真实载荷。
- `range` 使用原消息的 0-based 半开区间 `[start, stop)`，`remaining` 是该区间后的消息数。`--summary` 不输出正文；它仍统计全历史媒体。
- 默认 `--start 0 --limit 10`。每个文字字段默认最多4000字符，可通过 `--max-text-chars` 调整；超限追加明确标记，并在 `truncated_fields` 列出字段位置。工具参数/结果中的JSON字符串被截断后不能作为完整JSON使用。需要全文时显式提高有限上限并缩小消息范围。
- 总JSON输出默认最多24000字符，由 `--max-output-chars` 调整；超预算直接失败，不打印正文，也不截出无效JSON。媒体清单过大时摘要也可能超预算，需明确提高上限。
- `source` 包含输入路径、实际磁盘 key、读取字节数及 SHA-256；`history_type` 表示转换后的 `A1V2::History`。默认依次选择 A1V2、A1V1、v3、v2、v1；显式 `--key` 必须存在且受支持。选中不合约的格式直接报错，不回退。
- 上下文扩展的诊断输出使用解码后的 `tag`、`text` 和 `mode`，不包含序列化转义前缀。

### 安全与失败行为

脚本只读指定文件、只向stdout输出，不写入任何会话文件，不恢复备份、不生成派生历史、不启动应用、不调用模型。easysave读取的是同一次 `read_bytes()` 得到的JSON快照，指纹对应相同字节；调用正式 `raw_load()` 还原真实模型，而不是在辅助脚本中维护第二套对象图解码器。文件损坏、无法由 easysave 还原或 History 归一化失败时直接失败，不返回空历史掩盖错误。它不调用 `SessionStore.read_history()`，因该业务接口会清理未配对工具调用。

**只读取受信任的本地项目历史。** 官方easysave会按存储类型导入模块并重建实例，因此该工具不是处理任意外来 `.es` 的安全沙盒。预期History类型的导入不创建Application或启动服务；不要把文件扩展名和加载后的根类型检查误当作反序列化安全隔离。

脚本完整读取并还原输入对象图，减少的是开发助手 AI 需要阅读的正文和载荷，不是文件读取量或内存占用。若待展示字段存在循环，读取明确失败。新增媒体类型必须显式实现占位规则，不得静默输出原始载荷。

开发助手AI执行本脚本仍须遵守用户授权与运行时目录保护规则：不得借此扫描 `workspace/` 或读取代码文件。用户授权读取具体会话时，输入应限定到该会话非代码持久化文件；自动化校验、构建与应用启动仍需单独授权。

### 已授权实际读取记录（2026-10-14）

用户授权开发助手AI自行测试读取 `cc5108dd59ca` 会话。实际读到：23条消息（user 9、assistant 10、tool 4），两张PNG图片位于索引8、17；图片Base64分别为1,160,256和3,422,772字符，均在输出中替换为占位符。两条消息的 `forward_result_content` 保留，并在1000字符展示上限下明确标注截断；发送开关分别为开启、关闭。原文件4,720,963字节，多次读取指纹一致。摘要JSON仅1723字符；另读取索引6–8，确认工具调用、工具结果及其后图片消息的顺序和关联保留。以100字符总输出上限读取同一会话摘要时，脚本明确失败且未打印历史正文。后续会话变化后这些计数和指纹可能改变。

复用修订后再次执行同一会话的摘要读取，以及索引8、17的单消息读取（文字上限200字符）：正式 `History` 已还原，两张图片仍正确占位，23条消息、末条用户消息索引21、媒体身份及发送开关均与此前结果一致，输入文件SHA-256仍为 `d61b8009cd101c74244fd231738de4dd2b5f8f0c7c125af791d5566543959cc7`。辅助代码的 `load_history()` 现在返回真实History；原独立对象图解码器已移除。

该记录仅证明已授权会话的实际读取路径与两张图片占位输出；未声称音频、视频、损坏文件或其他部署场景已经运行验证，未执行构建、类型检查或应用启动。
