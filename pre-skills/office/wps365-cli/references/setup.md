# 安装、绑定与设备登录

## 安装

优先使用安装好的 CLI：`wps365-cli --version`。用户请求安装后，先检查 [官方项目](https://github.com/wps365-open/cli) 的发行和安装说明。

Windows 已实测原生 ZIP 安装。不要把 `curl ... | bash` 当作 PowerShell 命令，也不要直接执行未检查的远程脚本。官方安装脚本当前记录的发行方式：

- 版本入口 `https://open-docs.wpscdn.cn/cli/latest.txt`；验证返回值是预期的版本标签。
- 发行目录 `https://open-docs.wpscdn.cn/cli/releases/download/<版本标签>/`，或官方 GitHub Releases 对应标签。
- Windows x64 包 `wps365-cli-x86_64-pc-windows-gnu.zip`；ARM64 包 `wps365-cli-aarch64-pc-windows-gnu.zip`，按操作系统架构选择。
- 取同版本的 `checksums-sha256.txt`，精确按归档文件名找唯一哈希；不匹配、缺失或检查失败即停止。PowerShell 的 `Get-FileHash -Algorithm SHA256` 若不可用，可用系统 .NET SHA256 对文件流计算；不要关闭 TLS 或跳过哈希。GitHub API 限流时优先用官方 CDN 版本入口。
- 仅提取 `wps365-cli.exe`，安装到用户级目录（例如 `%LOCALAPPDATA%\wps365-cli`），不要未经确认覆盖已有二进制。按安装需求加入用户 PATH 和当前终端 PATH；旧终端或已启动的 Agent 不一定自动继承，必要时通过已知安装路径调用。完成后运行 `wps365-cli --version`。默认不做额外升级或安装其他 CLI。

## 首次绑定并授权

1. `wps365-cli config init --help` 与 `wps365-cli auth login --help`：先核对当前版本。
2. 未绑定时启动 `wps365-cli config init`；在 CLI 提示的 WPS 官方页面由用户登录，选择有权绑定的应用。已绑定就跳过；不要默认传 `--new` 或 `--force`。异步终端保留 Shell ID 与输出偏移，等待用户确认，再检查 CLI 是否成功。
3. `wps365-cli auth login --device`：生成临时授权页面，由用户在官方网页用拥有目标文件权限的账号确认。仅将授权页面提供给本次发起操作的用户，不转发到群聊，不要求用户把密码、授权码或 Token 发回来。有效期以本次终端提示为准（实测绑定 5 分钟、设备授权 10 分钟）。已知所需 scope 时，按 CLI 帮助显式请求合作所需最小权限；不要猜 scope 名称，官方流程可省略 `--scopes`，仍应让用户审核授权页。
4. 用 `wps365-cli user me` 或本次授权范围内的最小只读调用验证。`user me` 可能有独立权限；业务接口以实际服务端结果为准。提示 scope/文件权限不足时，先区分账号访问障碍和应用未获授权，必要时请管理员或用户处理，不尝试提取缓存令牌或用应用身份越权。
