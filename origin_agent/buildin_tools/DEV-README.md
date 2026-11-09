# buildin_tools/ — 内置工具与 BrowserSystem

## WebFetch工具移除（2026-11-09）

`extools/web_fetch.py`及其唯一WebFetch TOOLSET声明已删除，不保留兼容入口或替代工具；发现器继续按原规则扫描其他模块。extools工具集的目录说明仅保留归档与diff用途；Cron和动态端点仍由各自工具集提供。移除仅由该工具使用的DEFAULT_USER_AGENT、WEB_FETCH_MAX_CHARS及公共再导出，前端专用审批标签和预置技能引用同步清理。旧History与工具集加载记录不改写，无存储版本变化。

用户须保护本地进化修改后停机部署，在所有可能运行、提升或承担修复的fast/slow/fallback仓库中定向删除旧的`buildin_tools/extools/web_fetch.py`，再完整重启。普通重启不自动同步origin，run.py合并复制及fast仓库的force_init不会自动删除残留工具；只复制新源码仍可能使旧WebFetch被发现。前端标签更新由用户在既有运行时前端目录构建刷新；pre-skills不会自动覆盖已有skills，相关指导须用户定向合并。开发助手AI不操作运行时副本，仅源码/文档修改与只读差异审阅，未运行导入、测试、校验、构建或应用。

## 工具业务时间与公共元信息（2026-11-06，适配类型化结果）

ListSessions返回的`last_activity_at`、StartShell／StopShell返回的`shell.started_at`／`shell.last_activity_at`及ListDynamicEndpoints的`created_at`在工具适配层生成独立副本，显示运行机器本地时间与明确UTC偏移，精确到秒，例如`2026-11-06 14:30:00 +08:00`。转换先于ToolOutput包装，最终作为StructuredDataBlock数据交付。仅ListSessions原活动值0表示未知并展示null，不回退创建时间；其排序／分页先按原始数值进行，同秒不同小数值不因展示精度而重排。Shell／端点的0仍是合法纪元。

ScheduleCron、ListCronJobs、RescheduleCronJob及WaitCron也在`extools/cron_tools.py`适配层、包装ToolOutput之前转换next_run，列表同时转换last_run；null保持，格式同为本地秒级日期与UTC偏移。创建／重调度／WaitCron先转换成功结果副本，再从同一字段构造message，不再内嵌UTC ISO。列表显式读取CronTaskInfo字段投影，服务结果／任务快照不改；原error分支先返回，非法成功时间真实失败、不跳过坏条目或自动重试安排任务。CronRouter、CronTaskInfo和前端REST仍保持ISO string／None及微秒精度，Timer和持久化不改；取消／立即触发没有时间字段，用户wait_message及[cron-result]正文不做替换。

公共工具元信息不局限于上述工具：正式`ToolResultMessage.get_content`从call_meta为实际对话模型请求生成只读副本，application_time为带三位毫秒和偏移的文本，移除模型副本中的重复application_time_ms；数值耗时／相对偏移保持。主／子执行层的可读文本从各自同一个绝对毫秒快照派生，原计时口径保持。after只替换正式正文及is_error，call_meta独立保留；媒体、ModTextBlock和embedded_messages不因时间投影改变，不再从正文或媒体尾部普通TextBlock识别框架元信息。

共享SessionQueryPage／ShellInfo／DynamicEndpointInfo、服务及公开端点适配函数仍使用数值；导航栏、Shell REST、tool-resources及独立前端tool_call_meta的数值字段不变，不增加number|string兼容。旧History v1/v2先经加载在内存迁移为v3，再按正式call_meta投影；既有业务正文不回填，权威call_meta不因模型读取而改变，不恢复旧dict或附加文本结果协议。时间展示不额外升级存储版本，History v3及正式结果字段以下节为准。非法时间真实失败，Shell／Cron原错误与已发生副作用边界保持，不承诺回滚。目标／上传已有时间文本、任意用户正文和数值时长不做猜测转换。

用户保护进化内容并备份后须成组部署两个新增util模块、四个工具模块（含Cron适配）、正式messages、两执行层及元信息说明模型，并配套下文类型化结果／History v3、FileSystem和其他新增功能，不能只同步Cron消费者。完整重启可能运行／提升／修复的版本；已有fast普通重启不自动同步origin，force_init不是无损部署。时间格式本身无需单独构建前端，合并版本仍须按类型化结果完整部署并由用户构建前端；开发助手AI不操作运行时副本。仅源码／文档实施和只读审阅，未运行导入、测试、校验、构建或应用；已有部分场景的Agent反馈通过，见任务E4，不代表全部验收。新增Cron验收V43—V56仍待用户执行，原V20有关Cron工具保持ISO的要求由补充方案替代，前端ISO倒计时约束保持。

## 多Agent模式切换后接续（2026-11-09）

EnterMultiAgent/ExitMultiAgent保持原参数、safe等级和可用范围，新增accepts_following_calls=False。接受批次止于切换工具，之前的Read/RefreshIdentity仍执行，之后的调用由原批次规划丢弃，不审批/执行/补配对。Enter准备明确拒绝随意聊聊。

after_handle在工具结果提交后调用replace_loop(..., continue_reply=True)，继续返回loop_replaced和stop_current_round；旧Loop只收尾，新Loop自动从History继续，不需旧Agent再生成确认或用户补发消息。进入先由新身份主Agent开始，其他参与者按后续response_characters级联；退出由普通主Agent按原可见历史继续。非主参与者Exit权限保持，未扩大私有消息可见性。

Parent在成功切换停止出口保存前缀Read的延迟user媒体，失败不会启动新接续。工具失败/业务拒绝不登记接续；状态仅调用/运行期持有，不新增工具集、System、History或存储key。更新英文schema说明与中文注释，成组部署后端并重启；未运行工具、校验、测试或应用，人工验收见任务2026-11-09_1的V01—V32。

## RefreshIdentity会话化（2026-11-09）

core/safe的RefreshIdentity使用RefreshIdentityState保存本次预览，MAIN|MULTI_AGENT且main_agent_only；异步主体只读本次请求SOUL同级meta，返回applied=false/pending=true。结果提交后after_handle核对原Loop并登记重读，下一请求按最新已提交Profile应用；整批工具不改名，其他会话不受影响。同源改名需刷新，切换来源自动应用，头像编辑无须刷新。

sandbox_spaces通过所属Loop的公开is_primary_agent授权，不比较Runtime全局名称；进入/退出多Agent交接已应用身份，主提示词传入同次快照。名称不同沿History隔离，不改写旧消息或资源。无新工具集、审批或存储key，配套部署并完整重启；未运行工具、测试、校验、构建或应用，验收见任务2026-11-08_5。

## FileSystem拆分最终交付（2026-11-08）

filesystem工具集只通过Sandbox文件接口处理逻辑路径，包入口为空，独立模块各声明一个TOOLSET并沿既有发现器merge；共享_access/_metadata/_lsp不声明工具。工具名称、schema、原安全级别/可用范围、同步或异步/no_timeout及后续调用边界保持。ReadForward既有内置化、完整Profile图、媒体预算/顺序和单次材料归属保留；工具共享实例不存当前会话或文件状态。

| 工具 | 独立模块 |
| --- | --- |
| Read | tools/filesystem/read.py |
| Write | tools/filesystem/write.py |
| Delete | tools/filesystem/delete.py |
| PatchEdit | tools/filesystem/patch_edit.py |
| Copy | tools/filesystem/copy.py |
| Move | tools/filesystem/move.py |
| SearchFiles | tools/filesystem/search_files.py |
| Grep | tools/filesystem/grep.py |
| ReadForward | tools/filesystem/read_forward.py |
| ReadSessionVariables | tools/filesystem/read_session_variables.py |
| ListUploads | tools/filesystem/list_uploads.py |

其他工具的项目自有物理操作在原Sandbox授权后经架构查询FS，压缩/截图/解码等库边界保留。原四个工具文件、两个util I/O模块和宿主ReadForward入口均已退役；确切清单、成组部署及用户人工验收见[FileSystem文档](../system/filesystem/DEV-README.md#整批部署与回滚)。只做源码与差异审阅，未运行工具、发现器、校验、测试、构建或应用。

## 归档、差异与媒体文件访问（2026-11-08，阶段14）

74—75及细分项已完成。归档仍先由Sandbox授权源与目标，再在handler内部查询IFileSystem完成存在/类型检查、目录准备、原目标删除及ZIP分支自有walk；保留原覆盖顺序、格式推断、归档名、错误边界和结果。zipfile/tarfile/py7zr的压缩、解压及其内部读写归库边界，不新增回滚或改变原递归规则。

差异工具的扫描、文本探测和正文读取均委托FS，纯过滤/unified diff/限额和输出算法保持。为遵守模块导入不查询架构，原_FAST_ROOT/_ORIGIN_ROOT导入期resolve改到业务调用中的_resolve_fast_root：仍先解析本模块__file__再上溯原层数，origin相对fast的推导不变，不缓存FS实例。fork仍经原Sandbox路径解析与既有_FORK_ROOT_CACHE缓存；原UTF-8探测的两次读取、目录收集和错误结果保持。

Edge候选路径存在检查及浏览器截图/profile目录准备由FS完成；Sandbox授权、候选顺序、原CDP探测、进程登记和BrowserSystem关闭所有权保持。ScreenCapture保留Win32/GDI采集及Pillow.save，仅将授权后的目录准备委托FS。TemplateMatch的存在/类型与原始字节读取也委托FS，numpy.frombuffer仅解释字节、cv2.imdecode继续解码；原Unicode路径支持、空文件/OSError返回None、ROI/匹配/NMS及逐模板结果保持。Playwright/Pillow内部媒体写入不重新实现。

所有文件服务查询位于业务函数中，不新增FS参数、服务字段、System或后台任务。77—80项的全量调用与例外审阅已完成，分类见任务E15及[正式交付文档](../system/filesystem/DEV-README.md)。未运行归档/差异、浏览器、截图、图像匹配、导入、校验、构建或应用。

## 代码、前端与多Agent文件访问（2026-11-08，阶段13）

72—73及细分项已完成自有I/O迁移或调用核对。ValidateCode的语法/目录函数保持原业务签名，evolve.validator在实际读取、类型检查和递归扫描入口内部查询FS；纯summary不查询，validate_compile原subprocess流程不改。finalize_evolution仍先经Sandbox解析fork，再由FS检查目录，原运行期模板、报告及调用级进化意图保持。tools/code.py原调用无需加FS实参；开发助手AI只编辑这些正式运行期函数，没有调用验证器或进化工具。

ValidateFrontend仍先由Sandbox解析目标，目录/package.json检查在函数内部查询FS；system.pkgmgr已内部使用FS.which，原pnpm/npm与Windows.cmd策略保持。install/build命令、环境、超时、输出与错误边界保持，未执行命令。EnterMultiAgent模板流通过已有app.get_system(IFileSystem)打开，保留完整正文及原业务提交；RunSubAgent的显式历史路径仍先由Sandbox授权，再由FS检查存在/类型，恢复流程和错误范围保持。

ListSubAgents、profile_builder及角色resolver原业务签名已核对；目录/提示词沿Sandbox绑定访问，技能与共享模板loader内部查FS，纯render不查询。无FS参数传播、实例缓存、新工具/schema、System或存储key；模块导入只创建原TOOLSET，无架构查询。归档/差异及浏览器/自动化自有I/O现已按74—75处理，未运行工具、导入、校验、构建或应用。

## 技能和功能指导文件访问（2026-11-08，阶段9）

CreateSkill/RecallSkill继续通过Sandbox取得skills根，调用原签名的loader/manager；实际探测、扫描、读取、目录/占位文件创建和写入已由内部架构查询统一交给FS。参数校验、创建失败后的既有更新路径、逐支持文件错误、返回结构与命令策略保持，无FS参数传播。RecallMod继续使用原discover_mods/read_mod_documents及运行期路径上下文，loader负责经FS完成严格类型/身份/预算读取；关联/模板/可见性、单次消息及History职责不下沉。未运行工具、命令、导入、校验或应用。

## 搜索后端的物理I/O（2026-11-08，阶段8）

filesystem的SearchFiles/Grep工具继续委托system.search_engine，不在工具模块查询IFileSystem。后端入口通过Sandbox.bind_read检查授权目标，自有目录/忽略文件/正文与上下文读取、元信息、路径解析及ripgrep校验哈希统一经FS；子进程和溢出日志仍走Sandbox。Python回退、LF逐行处理、忽略规则、限额、结果结构及错误策略保持，算法未搬入FileSystem。工具发现器的源码/目录I/O也已委托，11个独立TOOLSET与既有排序/归并规则不变，未运行发现器、搜索、校验或应用。

## 运行期路径与包管理器（2026-11-08，阶段7）

tools/frontend.py的detect_package_manager改用system.pkgmgr，在函数内部查询FS.which；pnpm/npm顺序、Windows.cmd和缺失异常保持，不向工具增加FS参数。EnterMultiAgent的模板目录改用system.paths，纯render_multi_agent_prompt仍在util.templates；直接模板打开和前端目录探测已在73项委托FS。模块导入只建立工具声明，不查询架构或探测包管理器，未运行ValidateFrontend、构建、校验或应用。

## filesystem独立工具目录（2026-11-08，阶段3）

filesystem已改为`tools/filesystem/`子目录，11个工具各自放置handler、schema、工具类和单工具TOOLSET。包入口为空，无聚合声明；`_access.py`共享Sandbox/业务服务访问与修改记录辅助，`_metadata.py`负责同级meta解释，`_lsp.py`负责可选诊断；修改记录继续复用父目录`_file_changes.py`。图片尺寸和Read媒体路由仅由Read使用，留在read.py，不新增无实际复用的_media模块。

工具继续使用Sandbox逻辑API，不获取IFileSystem或直接对real Path执行文件I/O。Read与ReadForward保存已绑定访问对象，元信息及正文使用同一目标；Read文本正文分页与独立全文计行读取均沿同一绑定，保留原两次读取及LF计行语义，不宣称文件内容快照。目录列表按名称排序，目录项元信息沿原链接语义查询；同级meta按逻辑别名单独授权。

Read/ReadForward保留媒体能力/显式Profile/额度/客户端所有权；PatchEdit保留exact/regex/range、strict UTF-8、匹配错误和差异结果；五个写工具保持接触登记及必要修改记录在错误转换外提交。Move先执行源写权限检查，再读取元信息、建立目标父目录，实际移动仍由Sandbox再次校验两端。SearchFiles/Grep继续委托SearchEngine，后端物理I/O已委托FileSystem，搜索算法、回退和结果语义保持。

发现器继续递归扫描、跳过下划线与__init__模块、按路径导入并merge同名工具集；ToolRegistry现有工具名/定义查询按名称排序。旧`tools/filesystem.py`、`tools/read_forward.py`、`tools/session_variables.py`、`tools/list_uploads.py`已删除，不留TOOLSET转发。部署须同步整个新目录并定向清理这四个旧文件，合并复制不会自动清除旧声明；开发助手AI不操作workspace。当前只完成源码和阅读，未运行注册、导入、测试、构建或应用验证。

## 指定 Profile 多媒体转发内置化（2026-11-07，当前约定）

`tools/filesystem/read_forward.py` 独立声明 filesystem 的 TOOLSET，与同目录其他十个工具经既有 merge=True 流程合并。工具名仍为 ReadForward，safe/EVERY、异步、no_timeout，接受同批后续调用，无state或专属after；filesystem仍按需加载。宿主原自定义入口已移除，不保留read_forward工具集或别名。旧会话的加载记录不改写，仅有旧标记时需显式LoadToolset加载filesystem；旧History继续按ReadForward名称展示。随意聊聊沿已有filesystem白名单使用，其他Agent沿既有scope和safe交集。

参数仍为非空有序paths、profile_name和prompt，保留原字符串化/trim规则、重复路径与无独立文件数量上限。所有元数据校验通过后，在ILLMProfileStore同一个locked边界内完成按名称取得根成员和snapshot_profile，保留完整普通字段、自引用/互引用及共享节点。快照在首次await前完成，不随本次请求期间的配置编辑或删除改变；下一次调用重新按名称查询。目标必须配置llm_client_name，不使用调用方活动Profile或全局引用作回退，不递归转发，也不调用能力探针或消费Read的force_read_media_as_user。

Read与ReadForward共用entity.constant中七项媒体定义，以及util.media_files的guess_media_mime/classify_media_mime。MIME推断保持mimetypes既有语义，不新增格式/归一化或读取目标媒体来嗅探。单文件上限为图片20 MiB、音频25 MiB、视频50 MiB；原READ_FORWARD_MAX_PAYLOAD_BYTES继续限制最终内容块JSON为45 MiB。初检Base64长度只是拒绝用的下界，最终逐块as_object紧凑JSON的UTF-8计量包含data URL、标签、prompt、转义、数组括号和逗号，等于上限允许。文件读取后再次核对非空和单文件大小；文件变化不构成事务快照，额度不等于最终HTTP请求体或总进程内存限制。

正文读取前按顺序登记全部明确文件的ToolContext.agentspace_access，recursive=False；任一登记失败停止，非ws路径由既有服务忽略。登记上下文立即退出、不跨await，轮次锁仍由所属Loop收尾统一释放，不因后续文件失败撤销已登记项。文件按paths原顺序组成 `File <1-based index>: <logical path> (<MIME type>)` 标签和媒体交替块，末尾只附一次prompt，全部成功后才通过唯一Role.USER消息和一次逻辑chat交付。媒体可混合、重复项不去重，不拆批或发送文件级部分结果。

客户端由本次调用局部LLMClientScope取得，真实请求由ManagedLLMClient持有，唯一finally负责退役；原失败与同步退役失败不同则保留标准异常组。退役登记返回不代表SDK已物理关闭，迟到关闭失败仍归Runtime清理登记器。既有客户端/Provider重试保持，因此一次逻辑chat不保证只有一次HTTP请求，本工具不额外重试。发送前再次核对公开中断状态及Runtime准入，不为已取消/关闭调用创建客户端。

文件检查/读取仅转换SandboxError/OSError，Profile缺失只转换ProfileNotFoundError，登记只转换AgentspaceError；未知内部错误继续传播。作用域退役之后，仅已知UnsupportedModalityError/LLMAPIStatusError/LLMEmptyResponseError转换为明确目标错误，取消、停止、生命周期错误及相关异常组保持原边界。纯空白响应同样失败。正式ToolOutput仅含一个结构化content文字或明确error，错误标志独立；不向调用方History添加原始媒体或user follow-up，不自行保存History。诊断不输出媒体载荷、prompt或密钥。

用户须保护本地进化内容后停机，成组部署新内置模块、共用常量/辅助模块、Read依赖和工具集元数据到所有可能执行/提升/修复的版本，并从宿主custom_tools定向移除旧read_forward.py，否则同名工具注册直接失败。已有fast普通重启不自动同步origin，force_init不是无损部署；开发助手AI不操作workspace。回滚须成组恢复旧源码和唯一宿主扩展入口。无前端、System或存储格式/key变化，无需因本次单独构建前端。仅完成源码/文档与只读审阅，未运行实际导入、校验、测试、构建、应用或模型请求；人工验收见任务2026-11-05_2的V01—V24。

## 动态端点归属与编码返回值（2026-11-07）

dynamic工具集继续为TypedTool[None]，仅MAIN/MULTI_AGENT开放。Register/List/Unregister直接使用本次ToolContext.session_id及character_name，核对注入身份；缺失时明确拒绝，不能回退全会话查询或按全局name注销。handler只捕获专属Input/Conflict/NotFound业务异常，存储与意外错误继续交既有边界。

名称支持中文，Register归一化后返回逻辑name，url/absolute_url为逐段编码结果，不应重复编码；列表同样复用URL辅助函数并附absolute_url_note。0.0.0.0监听时绝对地址为仅供同机的127.0.0.1，浏览器用相对url，远端按实际入口。202仅表示队列接受，工具链/级联交替/空闲均由目标接收，其他忙碌Agent不代收；非法内容标准422，缺失注册404，不可用目标409。

2026-11-08工具说明同步空内容规则：content为空数组、空白字符串或仅含空白文字块时回退到message；两者均无非空白文字或合法媒体时，HTTP入口返回422且不入队，端点前缀不视为内容。Register返回说明、工具描述及DynamicEndpoints指导已同步；工具注册逻辑、schema及权限不变，未运行校验或应用。

状态与v2 JSON所有权留在component服务；三元身份允许跨归属同名、注销只影响自身。没有新工具权限、共享调用状态或History变化；完整指导见DynamicEndpoints mod。源码/文档实施未经过导入、校验、构建或应用验收。

## 类型化工具输出（2026-11-07，当前约定）

全部内置工具改用TypedTool[S]及关联TypedToolExecution[S]/ToolHandlerResult[S]；普通工具固定None并显式包装ToolOutput。四种调用状态分别用于历史压缩、目标变更、进入/退出多Agent；目标读取无状态，Loop身份从ToolContext与管理器确认。错误无state，状态不持久化。

Read的三种媒体沿原路由返回正式ImageBlock/AudioBlock/VideoBlock与StructuredDataBlock元数据；原_blocks出口对应ToolOutput.blocks，原_user_blocks出口对应ToolOutput.user_blocks。force_read_media_as_user、能力判断、转发、权限、额度及批次后续用户消息时机保持，运行期已取消旧特殊字段。RecallMod的完整ModTextBlock与轻量数据同序进入blocks，来源/可见性/预算保留。进度工具after显式读取单结构化正文；压缩after回填ToolOutput，保存/通知边界保持。

自动化及浏览器工具只迁移返回契约：ScreenCapture/BrowserScreenshot仍保存文件并返回路径，不新增内联媒体；不改变浏览器连接、窗口操作、进程或Sandbox权限。此节覆盖下文早期结果传输字段；未执行工具、导入、检查、构建或应用。

## 主会话列表工具（2026-11-06）

`tools/session_query.py`以唯一TOOLSET声明`ListSessions`（core／safe／MAIN | MULTI_AGENT、is_async=True）。普通模式、随意聊聊及多Agent主会话的参与Agent可用；不对普通子Agent／临时Agent开放，不使用主Agent目标变更guard。模块导入只创建无连接工具对象，按既有AST流程发现，无新增System或注册路径。

省略参数列出导航栏可进入的全部主会话，含随意聊聊及已归档记录。`loaded_only=true`只保留已加载主会话 Loop，含空闲Loop；`status`省略／null查询全部，active仅未归档，archived仅已归档。offset默认0且非负，limit默认20且范围1—100，均为严格整数，loaded_only为严格bool；未知字段和非法值拒绝，不转换／夹取。模型schema与执行校验共用SessionQueryRequest，通用reason与已登记内部注入键剥离后才校验，不忽略任意下划线参数。

返回sessions、筛选后total、原offset／limit及next_offset，每项只含id、title、last_activity_at、status、loop_type、loaded、processing、phase。按原始最后活动数值时间降序、同时间ID升序，置顶不影响顺序，0时间不改用创建时间、对外展示null，其他时间按上节展示为本地日期时间与偏移；现有last_activity_at在用户消息路径更新，不表示最近模型／工具／后台活动。已加载时类型为实际实例类型，未加载时为索引类型；processing沿用is_active，phase取快照或null。调用者自身和仍有Loop的归档会话均如实显示。

无参查询默认第一页；仅查已加载可传`{"loaded_only": true}`；继续翻页传前次next_offset及相同筛选，null表示结束。零匹配／越界offset返回空页，不伪造错误。跨页没有固定快照，期间变化可导致重复／遗漏；全索引投影与排序成本不因返回上限而消失。正文按需将id作为session_id交给ReadSession，不在此工具读取History。

handler在应用事件循环内同步调用ISessionManager.query_sessions，无await、磁盘或线程转交，不为查询创建Loop、不更改业务存储；正常工具History仍由原管线记录。参数前置错误和运行失败沿既有边界，不伪空。配套部署要求见根开发文档；未运行实际导入、测试、校验、构建或应用，人工验收见任务2026-11-06_1的V01—V27。

## 窗口矩形与独立Win32绑定（2026-11-06）

`automation/_win32.py` 只依赖标准库ctypes/wintypes，以独立`ctypes.WinDLL("user32", use_last_error=True)`包装固定十项API签名。窗口查找、子窗口枚举及截图矩形读取共用标准`wintypes.RECT`；两种枚举共用stdcall、BOOL/HWND/LPARAM的WNDENUMPROC。签名仅在辅助模块导入时显式设置，消费者不得改写，不使用旧`ctypes.windll.user32`的签名副作用。独立的是Python函数包装及签名缓存，不是另一份user32实现或进程隔离。

`get_window_rect`和`get_client_rect`每次分配局部RECT，原生返回零时立即读取当前线程last-error并抛标准WinError，不重试、不返回零矩形或空值。WindowFind和WindowEnumChild保留原dict字段与坐标含义；回调对象、结果列表和首个BaseException均为调用局部。回调失败停止采集，原生返回后优先原样抛异常，不交付部分结果。EnumWindows清零last-error后调用，FALSE且无回调异常则抛WinError；EnumChildWindows按返回值未使用的契约处理，正常无子窗口仍成功返回空列表。

ScreenCapture的客户区矩形读取及入口IsWindow使用新绑定；内部DC/GDI、PrintWindow/BitBlt回退、DPI、像素与资源释放保持既有实现，不据此宣称修复全部截图或64位GDI句柄问题。三工具名称、schema、危险等级、可用范围和同步handler保持。辅助模块没有TOOLSET，下划线文件由发现器跳过，消费者正常Python导入；不从包入口重新导出，不新增System、业务单例、持久化类型或第三方依赖。

用户须停机备份并保护本地进化修改，配套部署新增模块和三个消费者到所有可能运行、提升或修复的版本，完整重启Python进程。已有fast仓库普通重启不自动同步origin，force_init不是无损部署方案。回滚须配套恢复四个文件和进程，不能只删辅助模块。无前端构建或持久化迁移；开发助手AI仅源码修改和只读审阅，未运行导入、测试、校验、构建或应用。人工验收见任务`.tasks/2026-11-06_1_automation-win32-rect-binding.md`的V01—V14及R1.4，涵盖调用/导入顺序、旧包装签名扰动、回调及失效句柄失败、并发和原协议回归。

## 会话 TODO 与目标工具（2026-11-04）

`tools/session_goals.py` 以core TOOLSET提供七个主Agent专用工具：ReadTodos/UpdateTodos、StartGoal/UpdateGoal/AppendGoalLog/CloseGoal/ReadGoal。StartGoal critical，写工具write，读取safe，MAIN|MULTI_AGENT，独立子/临时Agent不可调用。所有七工具main_agent_only；多Agent非主参与者在工具定义/审批前/Registry/服务提交一致拒绝。

变更handle仅准备强类型请求，after_handle在History提交后核对goal_guard再写目标状态并回填真实receipt。StartGoal/CloseGoal不接受同批后续调用；StartGoal手动成功转脱手，非YOLO要求审批Profile，模式由既有HANDSFREE_MODE同步。关闭报告非空，成功需关联TODO均完成或有原因取消，失败可保留未完成项。计划/状态修改与Agent说明进入只追加日志，成功/失败关闭停止本轮，多Agent停止级联。

不修改原进度条、原审批豁免、压缩或其他工具权限。独立TODO和目标状态与History不回滚，严格expected_revision避免陈旧写。服务契约见[目标包文档](../system/session_goals/DEV-README.md)。仅源码/文档修改与只读审阅，未运行校验、导入、测试、构建或应用。

## Agent模型配置完整传递（2026-11-05）

RunSubAgent移除temperature schema/解析及编排传参，ensure_arguments明确拒绝旧参数，温度始终来自角色引用Profile。普通角色在启动构造时完整复制配置；RunTaskAgent在工具实际执行时经ISessionManager查询当前父主会话并capture最新已提交配置，不能使用产生调用时旧ToolContext副本或全局最近名称兜底。

profile_builder只构造entity.puretype.AgentProfile，非主角色保存完整固定Profile，主角色只保存multi共同提示词；删除AgentConfig适配、静态tools回填、客户端工厂与无消费者build_multi_agent_tools。主persona在每请求使用完整配置构造，保留动态空间/最终轮/工具权限。Enter准备不取得SDK，after及replace_loop交接当前主选择。Read沿原公共多模态入口消费完整副本，权限、审批及tool/user媒体路由保持。未新增持久化/测试入口，未运行校验或应用。

## CompressHistory摘要上下文扩展（2026-11-04，当前约定）

`CompressHistoryTool.after_handle` 在保留区链摘要全部准备成功、通过原中断检查且计算完移除调用ID后、第一次History替换/截断之前，调用公开 `loop.build_compression_summary_message(state.summary, session_id=session_id)` 构造唯一Role.USER会话摘要。构造时收集一次 `custom_hooks`，返回原system角色、原正文和原可见范围，并设置已有固定/动态后缀；不在handle、辅助摘要模型输入或各链摘要上执行钩子。构造后保持原逆序链替换、truncate_from、头部插入、保存、历史变更标记、token重置及公共后处理通知顺序。

业务拒绝、链摘要失败或现有提交前中断检查命中时不执行这次收集。固定后缀随可见摘要发送，动态后缀仍仅在该摘要是最后用户消息时发送，不强制固化或转移；有自身首次门控的钩子仍可返回空，不重置状态。后续模型请求不重新收集，mod仍只检查摘要原正文。`CompressToolChains`和内部Role.TOOL链摘要不收集，其他输入及工具权限、schema、MAIN范围不变。

`build_compression_summary_message` 的签名和上述调用时机保持，内部改为委托公开 `extend_summary_message_context` 一次，避免重复收集。该公共方法还用于超限旋转和单源/多源继承的Role.USER初始摘要：钩子收到新会话ID，保留各路径原角色名及可见性，每个新会话摘要只收集一次，不按父数量重复。新会话的唯一摘要可按原最后用户消息规则发送动态内容，后续输入会改变该条件；多Agent既有动态发送缺口保持。

无新History字段/key/type token、API、前端或依赖；既有hook异常政策、保存失败传播、输入配对和工具结果回填保持。用户需配套部署最终五个后端文件（BaseAgentLoop、LoopSessionManager模块、MultiAgentLoop、ColloquyLoop及CompressHistory）并重启，无需因本次单独重建前端。自动滑窗截断方向及实时失效的既有边界未修复，详见entry文档和任务 `.tasks/2026-11-04_1_compression-summary-context.md` V01—V30及R2.1；仅源码/文档实施与只读审阅，未运行测试、校验、导入、构建或应用。

## Read 媒体强制 user 路径（2026-11-03，当前约定）

Read从实际调用方的 `ToolContext.llm_profile.force_read_media_as_user` 取得单配置策略，媒体分支在首次await前固定本次bool。`filesystem.py::_select_read_media_route`为三种媒体共用的无I/O纯函数，显式访问六种能力字段，不改能力或Profile。真值规则如下：

| 开关 | tool能力 | user能力 | 出口 |
|---|---|---|---|
| false | true | 任意bool | 原 `_blocks` |
| false | false | true | 原 `_user_blocks` |
| false | false | false | 原单跳转发/无引用错误 |
| true | 任意bool | true | 原 `_user_blocks` |
| true | 任意bool | false | 原单跳转发/无引用错误，绝不回tool |

每个媒体分支先调用现有ensure获得完整能力，完整缓存命中不调用模型；缺失/不完整缓存沿既有六路探测，不再因单项已知跳过完整性检查。未知不是不支持，非bool状态快速失败。开关不改变model+base_url缓存、探针请求或六个实测值，因此开启后仍可能有tool探针媒体。

强制user且无user能力、无活动/全局引用时准确说明策略下不可交付，不谎称tool能力也不支持。转发仍是活动对应引用优先、为空才取全局引用，失败不切换其他引用；user日志记录force_user而不输出载荷。原大小限制、MIME、编码、meta、权限、配对、可用范围和同批接收保持。没有新增Read参数，模型不能覆盖开关。

仅新Read改变出口，旧History、其他工具、媒体实例发送开关与 `_user_blocks` 的Role.USER/system角色/受众及批次追加时机保持。user路径媒体不复制到tool卡片，也不扩展子会话实时follow-up展示。提示词描述与能力事实分开，子Agent取值时点见subagent文档。仅源码与文档实施、只读审阅，未运行测试、校验、构建、导入或应用；用户按任务2026-11-02_4_read-media-force-user-profile V01–V23及R1的24组路由自行验收。

## 功能指导读取（2026-11-01，当前约定）

`tools/mods.py`以标准TOOLSET声明RecallMod（core/safe/EVERY、同步handler）。省略names列名称/简介/关联/关键词，非空数组批量读取当前全文及机械递归关联；显式重复读取不依赖会话已加载状态。参数精确校验、同次去重、允许关联环；不调用LoadToolset、不扩权、无专属after副作用。

轻量结果字典与`result_text_blocks`分别交付，正文不重复放进字典。mod正文与名称/资源主会话/受众在ModTextBlock中保存；自有完整编码内容额度在handler返回之前检查，不包含框架追加的用户输入/媒体，不改预订协议。失败沿既有Registry/工具边界，输入参数错误有明确结果，读文件/模板错误不静默略过。

会话搜索仍只检索原对话消息范围，后缀提取使用统一get_message_suffix；主动工具正文不因此纳入检索。旧会话功能详细模板退役不改变各功能的工具实现或权限。仅源码和只读审阅，未运行校验、构建或应用。

`buildin_tools/` 承载从 `component/` 整体迁入的五个内置工具子包，目录名按项目约定使用 `buildin_tools`。审批已进一步迁入 [`system/approval/`](../system/approval/DEV-README.md)；Cron 路由与任务模型、动态端点服务和 MCP 管理入口仍在 [`component/`](../component/DEV-README.md)，该目录尚未完成最终 Component 专用整理。

## 文件结构与边界

以下文件登记沿用ReadForward内置化时64个Python文件／52个TOOLSET模块的历史基线；本次移除WebFetch模块后，按该基线扣减为63／51，extools实际文件登记同步为5／4。tools后续filesystem拆分的当前布局以本页「FileSystem拆分最终交付」为准，以下tools历史清单不表示全包当前数量。未重新核对全部历史数量，下面的数量不是运行校验结果，不包含可选 `custom_tools/`、`MCPRefresh` 或远程 MCP 工具。

| 子包 | 完整文件名 | 文件数 | TOOLSET 声明模块数 |
|---|---|---:|---:|
| `tools/` | `__init__.py`、`_file_changes.py`、`_history_compression.py`、`ask_question.py`、`code.py`、`compress_history.py`、`compress_tool_chains.py`、`filesystem.py`、`frontend.py`、`list_uploads.py`、`load_toolset.py`、`lsp.py`、`progress_tools.py`、`read_forward.py`、`refresh_identity.py`、`sandbox_spaces.py`、`session_query.py`、`session_search.py`、`session_variables.py`、`shell.py`、`show_tool.py`、`skills.py` | 22 | 19 |
| `multiagenttools/` | `__init__.py`、`agents_group.py`、`approval_subagent.py`、`chat_subagent.py`、`enter_multi_agent.py`、`exit_multi_agent.py`、`list_subagents.py`、`profile_builder.py`、`run_subagent.py`、`run_taskagent.py`、`stop_subagent.py`、`stop_taskagent.py` | 12 | 9 |
| `extools/` | `__init__.py`、`archive_tools.py`、`cron_tools.py`、`diff_tools.py`、`dynamic_endpoint_tools.py` | 5 | 4 |
| `browser/` | `__init__.py`、`_connection.py`、`close.py`、`connect.py`、`interact.py`、`launch.py`、`list_tabs.py`、`navigate.py`、`query.py`、`screenshot.py`、`system.py`、`tab.py`、`wait.py` | 13 | 10 |
| `automation/` | `__init__.py`、`_win32.py`、`keyboard_press.py`、`keyboard_type.py`、`mouse_click.py`、`mouse_drag.py`、`screen_capture.py`、`template_match.py`、`window_enum_child.py`、`window_find.py`、`window_focus.py` | 11 | 9 |

`buildin_tools/__init__.py` 是空包入口，不导入或重新导出工具、不注册工具、不导入 BrowserSystem、不访问 Application。五包的包入口与辅助模块不是额外工具来源；`agents_group.py` 是既有未实现入口，不补写功能或增加 `TOOLSET`。

`browser/system.py` 随包迁移但仍是实现 `IBrowserSystem` 的 System，由 Application 原装配清单注册，资源所有权与生命周期不变；`browser/_connection.py` 仅承载无状态辅助逻辑。`multiagenttools/profile_builder.py` 仍在多Agent工具包内，除进入多Agent模式工具使用外，还被 `gateway/session_manager.py` 的会话恢复构造与 `entry/multi_agent_loop.py::MultiAgentLoop.set_profile()` 调用；共享构造契约及延迟导入位置不因目录迁移改变。

---

## 异常定义包（2026-10-30）

内置工具与 BrowserSystem 消费的所有公共自定义异常统一 `from entity.error import X`，不从 Sandbox、Shell、角色档案、元数据或其他业务模块间接导入。全部 origin仓库自定义异常（含内部控制信号）只在 [异常定义包](../entity/error/DEV-README.md) 按职责子模块定义，并在 `__init__.py` 显式导出；本包不定义工具专用异常或兼容转发。标准库与第三方异常继续从原来源导入，`NotImplementedError` 等标准异常不迁移。私有 `_SourceUnavailable` 只从 `entity.error.session_export` 显式导入且不公开。

异常保留原 Exception 家族，不强行改 BaseModel；工具 before/handle/after、普通工具错误转换、审批拒绝、中断配对、必要保存失败与快速失败语义保持。`MetaFormatError` 定义已移至 `entity/error/util.py`，`util/file_metadata.py` 仍负责解析与抛出。`SessionExportError` 的所有公共子类保持同一唯一基类，不建立平行异常族。

异常不进入 easysave/typeref，存储 key、工具声明、System装配和资源所有权不变。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用。用户须停机完整部署新包与全部调用方并重启，注意合并复制旧文件残留；开发助手AI不操作 workspace。

## 工具系统

### 注册与发现

`buildin_tools/` 下全部工具来源（沿用历史登记基线并扣除WebFetch：`tools/` 19、`extools/` 4、`multiagenttools/` 9、`browser/` 10、`automation/` 9 个模块；tools当前布局以filesystem拆分章节为准）均使用 `BaseTool` 子类与顶层 `TOOLSET = BaseToolSet(...)` 声明；每个模块导入只创建无连接工具对象，不取得 Application、不注册、不创建运行时连接。自定义工具与 MCP 来源使用同一对象契约。历史来源迁移与完整用户验收不因本次数量登记被宣称完成，不能启动中间源码。

`ToolRegistry` 是依赖 RuntimeSystem 的 AsyncSystem，运行期通过 `get_system(IToolRegistry)` 取得唯一实例；注册期由 `ToolDiscoverySystem` 按 AST 识别顶层 `TOOLSET` 后，以 `register_toolset(toolset, merge=True)` 装载并执行一次 `preheat()`。模块级 registry 单例、函数式 `register`、`ToolEntry`/`ToolsetEntry` 镜像、`HandlerToolAdapter` 与 `UIEventRouter` 均已移除；AST 发现对退役的 `register_tools`、旧全局注册表导入与导入期注册直接失败。

内置发现顺序保持 `buildin_tools.tools` → `buildin_tools.extools` → `buildin_tools.multiagenttools` → `buildin_tools.automation` → `buildin_tools.browser`，各包内按路径排序；随后处理可选 `custom_tools/`，再显式注册 `component.mcp_tools` 中的 `MCPRefresh` 与工具集元数据。只扫描新五包，不同时扫描旧包或改为扫描 `buildin_tools/` 根。内置目录缺失、源码读取、AST、导入、预热、注册及同名冲突沿既有失败路径传播；仅可选 `custom_tools/` 不存在时跳过。

工具四阶段（工具调用前 `before_handle`、工具主体 `handle`、工具调用后处理 `after_handle`）与工具集 `preheat()` 的完整契约见 [`abstract/DEV-README.md`](../abstract/DEV-README.md)。专属后处理示例：

- 进度工具在主体内保留原会话资源更新逻辑，`after_handle` 直接通过当前 Sink 发送原 payload，业务 error 不发送成功 UI 更新。
- `EvolveCode` 在保存后的 `after_handle` 唯一请求进化关闭。
- `Enter/ExitMultiAgent` 主体只准备材料，`after_handle` 执行子Agent关闭（进入时）、目标 Loop 构造与 SessionManager 交接，完成后立即停止旧轮次。

公开 schema、危险等级、可用范围和工具名称按原声明保留。toolset 名称、availability、check_fn、requires_env、no_timeout、accepts_following_calls、preheat 及 before/handle/after 行为不变；模块级工具对象仍由唯一 Registry 共享持有。工具执行材料、History 引用与阶段状态属于单次调用，不写入共享工具实例或持久化存储。

工具来源包括：

- `buildin_tools/tools/` — 核心工具
- `buildin_tools/extools/` — 扩展工具
- `buildin_tools/multiagenttools/` — 多Agent工具
- `buildin_tools/browser/` — 浏览器控制工具
- `buildin_tools/automation/` — 桌面自动化工具
- `custom_tools/` — 用户自定义工具（若目录存在）
- MCP server — 由 `MCPSystem` 连接和注册远程工具；`component/mcp_tools.py` 仅显式声明管理工具，仍是五包之外的独立入口，正文见 [MCP 桥接](../component/DEV-README.md#mcp-桥接)。

### 核心工具（`buildin_tools/tools/`）

| 工具文件 | 主要工具 | 用途 |
|----------|----------|------|
| `filesystem/read.py` | `Read` | Sandbox绑定读取文本/目录/图片/音频/视频；保留原换行、分页、单行截断、meta及媒体路由 |
| `filesystem/write.py` | `Write` | 普通覆盖、追加及目录创建；保留截断尾部与修改记录 |
| `filesystem/delete.py` | `Delete` | 逐目标删除及逐目标结果/修改记录 |
| `filesystem/patch_edit.py` | `PatchEdit` | strict UTF-8文本的exact/regex/range匹配，原样写入换行 |
| `filesystem/copy.py` | `Copy` | 源可读、目标可写，记录实际目的路径 |
| `filesystem/move.py` | `Move` | 源与目标均可写，先拒绝只读源再创建目标父目录 |
| `filesystem/search_files.py` | `SearchFiles` | SearchEngine文件名搜索，保留ignore/hidden/full_scan/exhaustive策略 |
| `filesystem/grep.py` | `Grep` | SearchEngine正文搜索，保留LF行号、上下文与超限日志 |
| `filesystem/read_forward.py` | `ReadForward` | filesystem的指定Profile多媒体转发；按顺序发送多文件与唯一prompt，只返回模型文字，复用完整Profile快照、回复轮次文件登记和受控客户端退役 |
| `code.py` | `ValidateCode`, `EvolveCode` | 自我进化 |
| `shell.py` | `StartShell`、`ReadShell`、`WriteShell`、`InterruptShell`、`StopShell` | Windows ConPTY 长期 Shell会话：启动并输入、字符位置读取、复用输入、Ctrl-C 与强制停止 |
| `frontend.py` | `ValidateFrontend` | 前端构建验证 |
| `skills.py` | `RecallSkill`, `CreateSkill` | 技能管理（已并入 core 工具集） |
| `load_toolset.py` | `LoadToolset` | 按需加载工具集到当前会话（core 工具集，EVERY 可见性）；加载只改变已加载集合，返回名称仅供发现，工具仍须通过当前 Loop 的 scope、危险等级与运行时权限过滤 |
| `sandbox_spaces.py` | `AddSandboxSpace`、`RemoveSandboxSpace` | fast 模式全局动态沙盒空间增删；位于按需加载的 `sandbox` 工具集，critical，仅普通/多Agent模式主Agent可修改；用户也可通过命令菜单中的动态沙盒空间管理弹窗直接执行 REST CRUD |
| `ask_question.py` | `Ask` | 向前端提问（多问题表单：一次调用携带 1~N 个问题，每题独立单选/多选 + 可选自定义文本，推送 ask_request 后阻塞等待整表提交；answers 按题返回） |
| `progress_tools.py` | `UpdateTaskProgress`, `ClearTaskProgress` | 任务进度 |
| `show_tool.py` | `ShowTool` | 查看工具/工具集元数据；可见性按当前 Loop 口径分派，子Agent（SubAgentLoop/TaskAgentLoop）按动态口径（已加载工具集 ∩ scope ∩ check_fn）返回，与各自 LLM 工具表一致 |
| `filesystem/list_uploads.py` | `ListUploads` | 列出上传文件 |
| `compress_history.py` | `CompressHistory`（`CompressHistoryTool` + `TOOLSET`） | 会话历史压缩：`handle` 只校验参数并把 `summary`、保留轮次起点登记为调用态材料；结果提交后的 `after_handle` 重新扫描历史，把旧轮次替换为 Agent 撰写的会话摘要，并把保留轮次内的完整工具链重打包为伪造的 `CompressedToolChain` 调用 + 工具链摘要 Profile 生成的链摘要（`no_timeout`）。摘要模型调用前发「正在压缩历史...」，替换、`save_history()` 与 `reset_context_tokens()` 成功后发「压缩完成」；链摘要任一步失败直接传播、历史不变。排除当前调用所在链，故当前轮不被压缩 |
| `compress_tool_chains.py` | `CompressToolChains`（`CompressToolChainsTool` + `TOOLSET`） | 无业务参数；`after_handle` 在自身结果提交后扫描全部历史中的完整工具链并替换为链摘要，不截断轮次或插入会话摘要；普通用户消息与不带工具调用的回复保留，未完成链及纯压缩占位链跳过；本次调用自身所在链此时已完整，可一并被压缩（D11）。`core` / `MAIN` / `critical` / `no_timeout`，无符合条件链时更新已保存结果为零计数且不写历史 |
| `filesystem/read_session_variables.py` | `ReadSessionVariables` | filesystem工具集的safe整池只读工具；按ToolContext.resource_session_id读取全部数字/字符串、meta和问题，写入仍使用通用文件工具 |
| `session_search.py` | `ReadSession`、`RecallSession` | 会话区间读取与内容搜索；`RecallSession` 通过 `ToolRegistry` 的同步工具线程池执行全会话 History 读取与 BM25/RRF 计算，避免长时间检索占用事件循环，结果协议不变 |
| `session_query.py` | `ListSessions` | 在主事件循环只读查询主会话概况或已加载主会话Loop，按最后活动时间分页；不读取History或创建Loop |
| `lsp.py` | LSP 诊断 | LSP 服务器进程管理与代码诊断 |

### 文件工具的只读空间（2026-11-02）

`custom_mods:` 映射项目根功能指导目录，fast/fallback 均只读。Read、SearchFiles、Grep 等沿既有工具可用范围访问原文件；普通读取不渲染 mod 模板、不递归 related、不建立 ModTextBlock 来源或参与固着器去重，正式加载仍由 RecallMod/关键词路径承担。

Copy 只要求源可读、目的可写，因此允许从只读空间复制；目录目的仍必须不存在。Move 会修改源，工具入口在创建目标父目录前检查源写权限，Sandbox 再独立检查源和目的均可写，因此所有只读源均不可移出或重命名。只读空间也不能作为复制/移动目的，其他写入/删除操作继续按现有权限拒绝。Copy/Move 实际工具描述同步此契约，工具参数、危险等级与可用范围不变。

### 压缩工具共享逻辑

`buildin_tools/tools/_history_compression.py` 是两种压缩工具共享、无 History 副作用的模块：

- `prepare_tool_chain_replacements(messages, *, session_id, metadata_service, start_index=0, excluded_tool_call_ids=None)` 返回非持久化 `ToolChainReplacement` 列表，不修改 History。任一链的 tool_call_id 命中 `excluded_tool_call_ids` 时整条链跳过：`CompressHistory` 传 `{当前 tool_call_id}` 保护本轮，`CompressToolChains` 传空集合扫描全历史（含本次调用自身）。该消息后纯类型定义于 `entity/puretype_after/session.py`，通过 `entity.puretype_after` 显式导入，直接引用正式 `BaseMessage`，不由工具模块调用 `model_rebuild` 补装配；只有索引字段的 `ToolChainSpan` 仍属于消息前纯类型。
- `collect_tool_call_ids(messages, ranges)` 收集给定半开区间 [start, end) 内的真实 tool_call_id，供 after 保留内部移除事实及 suppress 资格校验；前端由独立 history_updated 指令重载，不按该列表重构正典历史。

链摘要统一由 `SessionMetadataService.generate_tool_chain_summary()` 生成，未设置工具链摘要 Profile 时回退目标会话活动 Profile。阈值复用 `TOOL_CHAIN_COMPRESS_MIN_CHARS`（4000 字符），不新增配置或模型用途引用。

两个工具的 `handle` 都不修改 History：`CompressHistory.handle` 只做参数边界校验并把 `summary`、`keep_start_idx` 作为调用态材料登记到 `ToolExecution.state`（业务错误时该材料为空，after 直接返回空效果）；`CompressToolChains.handle` 不接收业务参数。摘要准备、替换、保存、计数通知全部在结果写入并保存后的 `after_handle` 中执行：按 `start_index`/`excluded_tool_call_ids` 重新检测并预生成全部链摘要，任一摘要失败或期间协作式中断都直接传播、不提交压缩；全部摘要成功后才按逆序 `History.replace_range()`（`CompressHistory` 随后 `truncate_from(keep_start_idx)` 并在头部插入摘要消息），再 `save_history()`、`reset_context_tokens()`、完成通知。保存错误沿已有 History 生命周期传播，不声称写盘失败会自动回滚已修改的内存。

两者返回 `ToolPostprocessEffect`：`replacement_result` 携带 `success`、`tool_chains_compressed`、`messages_removed`（消息数净减少量）、`remaining`（压缩后的 History 消息数），由 post-commit 通道同步更新已保存的工具结果与通知（无符合条件链时为零计数，避免遗留 `_compression_pending` 占位）；`discarded_tool_call_ids` 为被替换/截断区间内的全部真实调用 ID，仅用于内部移除事实与 suppress 资格校验，不再作为丢弃批次后缀的协议发送。真实压缩保存成功后同步调用 `execution.mark_history_updated()`；ToolPostprocessor在必要结果回填保存后发送独立 `history_updated` 指令，前端完整重载骨架与按需正文。原完成系统通知通过效果的 `system_message` 延至指令后发送，取消/失败不发成功通知；保存成功后的取消仍根据调用级标记尝试发失效指令。`CompressToolChains` 仅当自身 ID 被 discard（自身链被替换）时 `suppress_tool_result_event=True`，此时不更新自身结果（该结果已随链离开 History，收尾通道会拒绝更新已移除的消息），否则正常更新并发送工具结果；`CompressHistory` 的当前调用位于保留轮次且其链被排除，因此始终不 suppress、始终更新自身结果。

链内工具调用消息的正文及媒体也会被摘要替代，只有链外消息保持原样；字符阈值不保证摘要 token 数一定更少。

两工具的 `critical` 在手动/脱手模式由用户审批，YOLO 模式免审批。`MAIN` 范围保留普通模式和随意聊聊会话，不向多Agent模式、子Agent或临时Agent扩展。本次没有新增 UI 事件或工具集；源码已实施，未运行构建、校验或应用验收。

### 会话变量工具

`ReadSessionVariables` 位于filesystem工具集，需先LoadToolset加载，safe、EVERY、同步handler由既有ToolRegistry执行器持有。没有会话选择参数，普通子Agent/临时Agent读父主会话池；临时Agent仍仅已加载∩TASKAGENT∩safe。service由`get_system(IAgentspaceService).session_variables`取得，读取的每个明确文件登记既有回复轮次接触，不锁整树，不创建UI事件。

返回完整原值、raw_value、raw_metadata、normalized metadata、条目/池级issues及scan_complete；工具与REST复用read_pool。无法完整扫描时显式诊断，池级预算拒绝返回error，不返回伪空列表。写入通过Read/Write/PatchEdit管理`ws:sessions/<sid>/variables/`中的JSON标量与同级.meta，数值限制仅提示，percent=true仅显示×100。主Agent统一共享结算，不提供原子增减或聊天回滚。

### 多模态能力生命周期（S14）

Read的能力缓存查询、自动探测与转发经 `get_system(IModalityCapabilitySystem)` 调用；System持有共享锁、探针媒体、缓存路径和完整请求任务，纯媒体内容块构造仍从模块导入。关闭封闭新模型请求并等待六路子探针真实结束后再释放锁；明确停止和生命周期异常不得转换为普通工具结果。缓存与Read的媒体协议保持。

### BrowserSystem 生命周期迁移（S13）

`buildin_tools/browser/system.py::BrowserSystem` 依赖 RuntimeSystem，唯一持有 Playwright、CDP连接、当前端点及应用启动的无头进程。virtual_awake不加载Playwright或启动浏览器；工具运行期通过get_system(IBrowserSystem)查询，原_connection仅保留无状态探测、标签页定位与DOM函数，常量由entity/constant/browser.py导出。

连接请求经TaskOwner.run_request管理并以连接锁串行化，部分连接失败释放已取得资源。断连及原生进程回收各有明确持有的清理任务，取消调用方等待不取消真实释放；关闭超时/失败上报并保留资源引用。多次无头启动保留每个自有进程句柄，不覆盖丢失旧进程；只有这些登记进程会被终止，用户自己启动的浏览器不被杀死。最终注销先停止请求，再尝试独立资源释放并传播全部失败，main.py不再重复cleanup。工具handler任务与其他浏览器操作先由ToolRegistry收尾，应用级关闭编排由 Application 统一执行。

### LSP 工具生命周期

LSP工具与文件修改后的诊断附加统一通过 `Application.current().get_system(ILSPManager)` 调用。System唤醒只绑定Runtime主loop与Sandbox，pyright仍由LSPStart按需启动；工具不再传入Sandbox或创建独立manager。启动/替换和关闭均确认进程及reader线程实际结局，关闭失败传播，main.py不再执行另一套cleanup。

### Read 正文单行限制

`Read` 的可选参数 `max_line_chars` 默认 1000，只接受大于等于 1 的整数；可以显式提高或降低，没有关闭值或额外硬上限。handler 在路径解析之前校验所有分支的参数：bool、浮点数（包括 1000.0）、字符串、null、0、负数、数组和对象均返回 `max_line_chars must be a positive integer`。只有省略参数才使用默认值；合法值在目录和媒体分支中忽略，不影响它们的返回结构。

文本先按 `offset`/`limit` 分页，再由 `util/text_preview.py::truncate_lf_lines` 逐行处理展示内容。函数没有 I/O，只复用 `util.text_codec` 的 LF 分行/行尾处理，不改变 `Sandbox.read()` 的原文读取和内部 `limit=0` 路径。正文按 Python str 的 Unicode 码点计数，不按字节或字素簇计数；空格、制表符及孤立 CR 计入，LF/CRLF 行尾不计入，组合字符或 ZWJ 序列可能在边界处被切开。

超限行保留前 N 个码点，附加 ` ... [truncated]`（含前导空格），再接原行尾；标识和行尾不占 N 的额度。未超限行保持原文，不插入行号、不折行、不补末尾换行；仅 LF 分行，保留原有 LF/CRLF。成功文本结果增加：

- `max_line_chars`：本次有效上限。
- `truncated`：本次正文是否至少一行发生字符截断，非分页状态。
- `truncated_lines`：实际截断行在原文件中的绝对 **0-indexed** 索引，和 offset 口径一致；未截断时为空列表，原文已有标识不影响判断。

空文件或 offset 到达/越过 EOF 时正文为空、`truncated=false`、截断索引为空列表。`total_lines`、`remaining` 均在展示截断前按原文统计；`remaining=0` 仍可同时 `truncated=true`。例如无末尾换行的 `abcdef`，上限 3 时返回 `abc ... [truncated]`，截断索引为 `[0]`。需要完整长行时保持 offset/limit 并显式提高有限的 max_line_chars 重读；没有字符 offset 续读或无限制模式。

截断标识不是原文件内容，截断行不是完整原文；使用 PatchEdit 时不得把人工标识当作匹配或写回内容，也不得把可见前缀误当成整行。PatchEdit 的内部完整读取、原文匹配和写回行为不变。

单行保护不保证结果总量有界，也不减少 Sandbox 全文件读取、解码及重复计行的内存/I/O 开销。目录条目、媒体载荷及转发描述、自动附带 `meta` 均不应用该限制，未添加上述文本结果字段。显式把 `.meta` 作为文本目标则应用该限制，详见下节。

### Read 元数据文件

仅 `Read` 支持自动附带元数据文件：目标完整名称追加 `.meta`，例如 `ws:a.md` 对应 `ws:a.md.meta`，`ws:docs` 对应同级 `ws:docs.meta`，不是目录内部的 `.meta`。命名空间根目录（含等价当前目录写法或指向根目录的别名）不附带元数据；显式读取后缀为 `.meta` 的目标不继续嵌套。后缀识别不区分大小写，自动查找统一追加小写 `.meta`。

- 目录列表隐藏后缀匹配且为文件的条目，保留同后缀目录；`count` 为过滤后数量。`Sandbox.list_dir`、SearchFiles、Grep、Agentspace 文件树和写入/移动/删除工具不变。
- `util/file_metadata.py::parse_meta_content(content)` 是不执行 I/O 的共享解析入口。独立成行的 `[key]` 开始字段，键名不 trim、区分大小写，不允许空/纯空白键或键内方括号、CR、LF。标记行外侧没有空白；LF/CRLF 为行界，孤立 CR 仍是内容。
- 每个值一直延续到下一个键标记或文件末尾，缩进、空行、CRLF、孤立 CR 与末尾换行原样保留。独立的 `[text]` 是新键，不提供转义语法。
- 空文件或全空白文件得到 `{}`；无值键得到空字符串。重复键、非法的整行方括号标记、首个键前的非空文字抛带行号的 `MetaFormatError`，不返回部分解析字典。
- 文本、图片、音频、视频和目录成功结果均可包含普通 `meta` 字段：正常为 `dict[str, str]`，缺失省略，读取/登记/解析失败为错误字符串，不影响原目标结果；不同于内部工具统计字段 `_meta`。
- 自动附带的元数据经 `Sandbox.resolve_read` 与 `Sandbox.read(limit=0)` 完整读取和现有编码探测，不使用正文 offset/limit/max_line_chars；显式将 `.meta` 作为 Read 文本目标时，正文应用分页和单行字符限制，仍不查找 `.meta.meta`。明确 `ws:` 元数据文件登记当前回复轮次文件接触，登记失败不读取。各媒体 `_blocks`、`_user_blocks` 和转发 description 保持不变。
- 当前只返回元数据，不解释或执行键的业务含义，不自动生成或随移动/删除维护文件。会话视觉源目录的 `redirect` 字段由会话视觉资源服务按单层规则消费；`Read` 仍只返回原目录元数据，不跟随目标目录。

### 扩展工具集（`buildin_tools/extools/`）

| 工具文件 | 用途 |
|----------|------|
| `cron_tools.py` | 一次性/周期性后台定时任务 |
| `dynamic_endpoint_tools.py` | 动态端点工具（仅参数解析与 `DynamicEndpointSystem` 结果适配） |
| `archive_tools.py` | 归档工具 |
| `diff_tools.py` | diff 工具 |

动态端点的恢复、持久化、关闭与唯一所有权仍属于 `component/dynamic_endpoints.py::DynamicEndpointSystem`，详见 [动态端点服务](../component/DEV-README.md#动态端点服务)。`cron_tools.py` 仍依赖保留原位的 `component.cron_tasks`；Cron 路由、持久化和关闭约定见 [Cron 路由](../component/DEV-README.md#cron-路由)。

> **已移除的工具**：CSV / Excel / DOCX / PDF / 音视频处理 / 浏览器自动化 / GUI 自动化 / 图表生成等文档与媒体处理能力已从 extools 中移除。这些能力应通过 skill 实现（在 `pre-skills/` 或 `skills/` 中编写对应的 `SKILL.md` 和辅助脚本）。

### 多Agent工具（`buildin_tools/multiagenttools/`）

详见 [`subagent/DEV-README.md`](../subagent/DEV-README.md)。子Agent和临时Agent没有应用层数量上限；启动成功返回 `success` 与 `session_id`，不再返回旧排队字段。停止普通子Agent时通过 `session_path` 返回历史路径；停止响应不含旧队列晋升记录或排队提示。

| 工具文件 | 主要工具 | 用途 |
|----------|----------|------|
| `list_subagents.py` | `ListSubAgents` | 动态扫描角色档案，列出名称、类型、简介和运行状态 |
| `run_subagent.py` | `RunSubAgent` | 按动态角色档案启动子Agent |
| `run_taskagent.py` | `RunTaskAgent` | 使用活动 LLM Profile 快照启动临时Agent |
| `stop_taskagent.py` | `StopTaskAgent` | 提前终止临时Agent，不保存历史 |
| `stop_subagent.py` | `StopSubAgent` | 停止子Agent并保存临时 `.es` 历史 |
| `chat_subagent.py` | `ChatSubAgent` | 向子Agent发送消息 |
| `approval_subagent.py` | `ApprovalSubAgent` | 审批子Agent的工具调用 |
| `enter_multi_agent.py` | `EnterMultiAgent` | 切换到多Agent协作模式 |
| `exit_multi_agent.py` | `ExitMultiAgent` | 退出多Agent协作模式 |
| `agents_group.py` | `AgentsGroup` | Agent分组管理（当前未实现） |
| `profile_builder.py` | — | 动态角色档案到多Agent运行时 Profile 的构造 |

### 浏览器与桌面自动化工具

`browser/` 的十个工具声明模块为 `close.py`、`connect.py`、`interact.py`、`launch.py`、`list_tabs.py`、`navigate.py`、`query.py`、`screenshot.py`、`tab.py`、`wait.py`；`system.py` 和 `_connection.py` 的服务与无状态辅助边界见前述 BrowserSystem 生命周期约定。`automation/` 的九个工具声明模块为文件清单中除 `__init__.py` 和 `_win32.py` 外的九个模块；`mouse_drag.py` 继续复用 `buildin_tools.automation.mouse_click` 的 `_BUTTON_MESSAGES`，不引入第二份工具或资源所有者。

---

## Shell会话工具集

`ShellInfo.termination` 使用 `natural`、`forced`、`error` 区分 Shell 终止方式；`exit_code` 仍仅表示被托管进程的退出码，`StopShell` 返回 `stopped=true` 时不因非零退出码失败。输出规范化器折叠 PowerShell/PSReadLine 的 CR、退格和 CSI 重绘，启动阶段先等待当前 PTY 的初始输出稳定再写首条命令。

powershell/pwsh 使用 `-NoProfile`，并在启动阶段通过内部 `-Command` 优先尝试移除 PSReadLine；移除失败时回退为关闭预测。第一阶段不提供 PowerShell 历史、预测、方向键等行编辑能力。Shell 单行输入使用单独 CR（`\r`）提交。Agent 使用显式 `EVOLVE_PYTHON` 和 namespace 环境变量，不依赖用户 Profile 中的别名、函数或自动激活环境。

ShellManager 使用 pywinpty 高层 `PtyProcess` 的 socket reader；通过受保护的 `PYWINPTY_BACKEND=0` 环境切换强制 ConPTY，停止使用 `close(force=True)`，不直接依赖低层 PTY 读取/关闭 API。每个原始输出块都会刷新活动时间；无换行提示符在静默窗口后提交并立即以 `quiet` 返回，不等待 30 秒硬截止。Shell会话跨命令和回复轮次复用；单条命令完成、读等待超时或当前回复结束均不要求 `StopShell`，只有明确需要终结整个 Shell 时才调用。`StopShell` 的 `stopped` 表示资源清理是否确认完成；未完成时返回 cleanup pending，不删除仍在收尾的会话。

旧 `RunCommand`、`RunPython`、`InstallPackage`、`StartBackgroundService`、`StopBackgroundService`、`StartWatchingService` 及 `python`/`background` 工具集已移除；内部 `SubprocessRunner` 继续供验证、搜索等基础设施使用。

## 全局动态沙盒空间工具集

- `sandbox` 是 fast-only 的按需加载工具集，不属于默认 `core`；主Agent先通过 `LoadToolset` 加载。
- `AddSandboxSpace` 要求显式提供名称、规范化绝对路径、用途描述、`is_readonly` 和审批原因；同名同配置幂等，同名不同配置拒绝覆盖。
- `RemoveSandboxSpace` 按名称撤销后续逻辑路径解析；缺失名称幂等。
- 两个工具均为 critical：手动/脱手模式由用户亲自审批，YOLO 按全局语义自动批准。
- 普通模式与多Agent模式主Agent可修改；非主参与Agent不接收工具定义且 handler 二次拒绝。随意聊聊会话的工具集白名单有意不包含 `sandbox`。
- 已配置空间由 fast 模式所有 Agent 共享。动态只读与内置只读空间一致，只限制标准 Sandbox 文件 API，不是 Shell/Python/后台进程的 OS 级 ACL。

## 成功文件目标操作记录

`buildin_tools/tools/filesystem/`的五种写工具私有handler统一接收`ToolExecution`；`buildin_tools/tools/_file_changes.py::FileChangeRecorder`在本次调用开始时固定`resource_session_id`、实际会话ID与角色，取得唯一`AgentspaceService.file_changes`。共享模块导入不访问Application，也不新增TOOLSET。

每个显式目标的文件操作成功后，同步把`SessionFileChangeOperation`纯元数据交Store保存；必要保存放在原SandboxError/Exception转换范围之外，失败沿LifecycleFailure触发应用级失败关闭，不包装为普通工具error继续批次。Write和PatchEdit先登记成功，再执行原有可选LSP诊断；公开schema、结果payload、审批与工具权限不变。

Delete逐paths目标记录，失败项继续原错误结果，成功项在catch之外保存，目录只记一条。Copy只记实际目的，Move源与实际目的两行共享一次全局操作。`Sandbox.copy/copy_folder/move`现在返回真实目的`ResolvedPath`，可继续忽略返回值；文件复制/移动到已有目录时用shutil真实返回的子路径，不猜测请求destination。

取消同时检查`ToolExecution.cancel_requested`和会话轮次中断。必要保存前最后采样已取消则不记账，保存开始后不因后来中断回滚此前成功目标；原生线程的停止/等待仍由原ToolRegistry负责。成功同内容覆盖、已存在目录创建或删除不存在文件也计操作次数。父目录自动创建与目录内部文件不展开；Shell、脚本和自定义工具不纳入此来源范围。仅完成源码与只读审阅，未运行验证。

## 文件修改目录树的记录口径

五种文件工具仍只在真实目标成功后调用`FileChangeRecorder`。目录目标也保留为目录条目显示，但不递归展开目录内部文件；父目录结构节点由前端合成且不计数。Write/Copy/Move在目标操作前由Sandbox返回本次实际递归创建的父目录，目标成功后逐条记录这些目录；已存在目录不重复记录。

`SessionFileChangeStore`为每个逻辑路径持久化`display_state`和`created_by_session`。首次创建/复制目的/移动目的为created，已有路径后续修改保持created；删除已有路径显示deleted，删除会话新增路径则隐藏；删除后再次创建/复制目的/移动目的进入modified。Move源按路径历史决定红色可见或隐藏，Move目的按历史决定created/modified。全局成功操作次数和隐藏删除次数仍保留，失败/取消边界不变。

## Agentspace 文件接触登记

内置工具通过 `ToolContext.agentspace_access()` 把明确的 `ws:` 路径登记到当前 Agent 回复轮次。

`ws:` 路径必须使用规范的逻辑路径格式：路径段之间使用 `/`，但不能以 `/` 或 `\` 开始或结束，也不能包含 `\`。例如目录应写成 `ws:reports/2026`，不能写成 `ws:reports/2026/` 或 `ws:reports\2026`。文档中用于表示目录的末尾 `/` 只是说明性记号，不是文件工具参数的一部分。不自动删除末尾斜杠或把反斜杠转换成正斜杠；不符合格式时，路径锁登记会先失败，工具返回 `Agentspace access lock failed`，不会继续执行读写或创建目录。

限制末尾斜杠是为了让 `ws:reports` 与 `ws:reports/` 不产生两个逻辑身份；限制反斜杠是为了不让 Windows 物理路径分隔符混入逻辑路径。唯一的逻辑表示可以保证路径锁、父子路径匹配、文件变化事件和文件修改记录使用同一身份。

- `Read` 与单文件 `Grep` 登记精确文件；目录读取/搜索不锁整树。
- `Write`、`PatchEdit` 登记目标；`Copy`、`Move` 同时登记源和目标；目录 `Move/Delete` 使用递归锁。
- `StartShell` 在 `cwd` 为 `ws:` 时登记当前回复轮次的递归 cwd；Shell会话返回后继续运行，因此该登记不宣称覆盖后台阶段。
- 登记失败时工具 fail-closed；非 `ws:` 命名空间保持原行为。
- `Delete` 的 schema、危险等级、审批和永久删除行为完全不变。Agentspace 垃圾桶只属于网页编辑器的用户删除 API。
- custom tools、MCP 和绕过应用的外部进程无法可靠事前识别路径，由 watcher 与版本冲突机制处理，不宣称预锁。

---

## Read媒体来源与主会话发送开关

Read原有能力路由、审批与返回结构保持；`prepare_tool_result`把tool_call_id传给 `tool_result_to_content` / `tool_result_to_follow_up`，实际媒体块记录逻辑path和来源工具ID，不采信absolute_path。user路径follow-up虽然是system角色用户消息，也有可定位的独立媒体实例；客户端传入的内部media_id/send_multimodal/verified不被blocks_from_dicts采纳。

主会话媒体输入Tab控制已经进入History的独立块，不禁止重新Read；每次重新Read的新块默认开启。关闭不会删除原媒体，也不改变工具集权限或审批。

ModalityCapabilitySystem新 `describe_media_block`返回结构化成功描述/明确不可用；只对明确UnsupportedModality或窄400模态拒绝允许不可用，网络/认证/超时/未知400/空描述失败。主请求准备只缓存成功描述，不再把旧错误模板当成功文字。原Read的 `forward_modality_to_ref_profile`仍返回原str/错误模板协议，正式媒体描述请求复用共享单跳调用，旧空媒体文字提示分支保留；不把工具旧返回格式扩展为本次新REST类型。

旧描述字段未证明成功时，主会话需要描述会重新取得一次成功结果。关闭仍允许向转发模型发原媒体，不是所有模型的隐私禁传。已实施，未运行验证。

---

## 会话视觉资源重定向

`stage/`、`site/` 与 `chat-style/` 的源目录可以使用同级 `.meta` 文件的 `[redirect]` 字段复用其他逻辑目录。服务端只解析源目录一次，合法目标由稳定视觉入口通过 HTTP 307 使用；缺失或非法配置静默回退源目录。前端 Hook 不解析 `.meta`，只消费最终入口并通过 Agentspace 事件与 HEAD 版本探测刷新。会话状态 REST 及扩展调用方可通过公开服务接口读取三项非持久化视觉资源状态。`Read` 对源目录保留原始元数据语义，并只将非法 `redirect` 原因放入 `meta.redirect`。

## Browser 接口槽位、最终资源等待与 Runtime 约定

BrowserSystem 使用 `IBrowserSystem` 作为依赖、查询和 Application 注册槽位。工具模块只通过接口访问运行期服务；浏览器资源所有权仍由具体实现持有，路径迁移不新增槽位、实例或依赖边。

Browser最终注销对已登记的自有无头Popen只请求一次终止，再观察同一实例退出；不因短窗口返回就宣称收回、不重复taskkill，不杀用户浏览器。CDP/driver真实释放仍归清理登记器。当前仅源码实施与只读审阅，未运行校验、构建或应用；用户需部署后验收。

Runtime 依赖继承记录（2026-10-30）：`IBrowserSystem` 改继承 `IDPRuntimeSystem`，具体实现仍只继承接口。构造移除重复 Runtime 声明，其余业务依赖不变；Runtime 与 Logger 依赖由公共基类链自动加入，最终依赖集合和注册槽位不变。当时 Browser 接口移除重复抽象 `runtime`，具体实现的缓存属性覆写、唤醒赋值和已有 `_runtime` 引用仍保留，framework 解绑后的关闭期仍使用已有引用，不改成公共属性的动态查询；该缓存保留约定由下述当前约定覆盖。浏览器进程的业务和资源所有权保持，无持久化或前端变更。未运行校验、构建、实际导入或应用。

Runtime 属性与关闭准备（2026-10-30，当前约定）：Browser 移除 Runtime 缓存与具体属性覆写，统一继承 `runtime`。关闭主体更名为 `virtual_prepare_shutdown`，Application 在绑定期间等待它，真正 framework 钩子只核对结果。释放 Browser 等服务前先有 Registry 真实工作屏障，不把图上独立视为工具运行时不会使用这些服务。Browser 的登记器 release 闭包仅使用既有 browser/driver 引用，纯连接释放 pending 由原登记器承接；自有进程仍实际等待，不查杀用户浏览器。

无新增槽位或依赖边，不改 third、前端、持久化、审批授权或 5 秒硬截止。日志退出和工具线程池软观察的既存限制不在本轮扩大修复。仅源码及只读审阅，未运行校验、导入、测试、构建或应用。审批的对应约定见[`system/approval/DEV-README.md`](../system/approval/DEV-README.md)；Cron、DynamicEndpoint 的对应约定保留在 [`component/DEV-README.md`](../component/DEV-README.md#runtime-属性与关闭准备2026-10-30当前约定)。

## 包迁移与完整部署边界

origin仓库的旧 `component/tools/`、`component/extools/`、`component/multiagenttools/`、`component/browser/`、`component/automation/` 不保留兼容代理、转发入口、重复 `TOOLSET`、别名或 `sys.modules` 注入。旧五包的 Python 导入路径失效；未纳入本任务清单的外部调用方需要由用户同步迁移。工具名称、工具集名称、schema、权限、生命周期及存储语义保持，目录迁移本身不新增持久化格式或版本。

`run.py` 的合并复制不会清除目标侧独有的旧文件：fast仓库从来不先删除；进化时 fast→fallback 备份和 slow→fast 提升也采用合并覆盖。`force_init` 对 slow仓库与 fallback仓库是先删除再复制，但对 fast仓库仍只是合并覆盖，因此即使启用 `force_init`，fast 中旧五包也不会自动清除。本次不改 `run.py`、`.gitignore` 或复制过滤规则。

用户应在停止应用后完整部署新 `buildin_tools/` 和全部直接调用方，避免运行进程内混装新旧代码；在确认并保护本地进化内容与其他本地修改后，按实际部署范围定向处理 fast/slow/fallback 仓库中的旧 `component` 五包。处理对象仅为 `tools`、`extools`、`multiagenttools`、`browser`、`automation`，保留 `component` 的其他服务与用户内容；不能以删除整个 `component/` 或整个 `workspace/` 运行时根目录作为默认处理方式。

2026-11-02审批包后续迁移独立于上述五包：其新包、调用方、共享宿主扩展的一致部署与旧`component/approval/`定向处理应遵循[审批系统文档](../system/approval/DEV-README.md)，不将审批目录直接并入旧五包删除清单；MCP/Cron/动态端点和所有持久化数据继续保留。

开发助手AI不检查、读取、修改或清理运行时副本，不替用户运行应用、实际导入、校验、测试或构建。上述部署说明供用户执行，不构成开发助手AI操作运行时副本的授权；本文保留各项既有未运行验收声明，不将文档迁移或只读审阅视为运行通过。
