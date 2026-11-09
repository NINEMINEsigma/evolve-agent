"""前端构建签名常量。"""

# 前端构建签名缓存文件名，位于 frontend 目录下。
FRONTEND_BUILD_SIGNATURE_FILE = ".frontend_build_signature.json"

# 根目录级签名源文件清单，路径相对于 frontend 目录。
FRONTEND_BUILD_SIGNATURE_SOURCES = [
    "package.json",
    ".npmrc",
    "pnpm-workspace.yaml",
    "tsconfig.json",
    "tsconfig.app.json",
    "tsconfig.node.json",
    "vite.config.ts",
    "vite.export.config.ts",
    "index.html",
]
