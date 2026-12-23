# easysave

从 Unity 插件 EasySave3 中取得灵感的 Python 对象持久化库。它通过引用图保存对象之间的共享引用，并使用 JSON 文件保存多个 key 对应的记录。

## 公共 API

- `save(key, config, data)`：读取目标文件中的键值表，更新指定 key，并以类型保留格式保存对象。`EasySaveConfig.compress_type` 为 `None` 时保存普通 JSON；设为 `"zip"` 时保存为包含 JSON 数据的 ZIP 文件。
- `load(key, config)`：读取主目标文件并还原指定 key；当配置为 `compress_type="zip"` 时先解压 ZIP 中的 JSON 数据。不会读取、删除或恢复备份文件。
- `contains(key, config)`：检查主目标文件中是否存在指定 key，并按照配置读取普通 JSON 或 ZIP 文件。
- `raw_save(data)` / `raw_load(refs)`：执行内存中的引用图序列化和反序列化。

保存 BaseModel 时必须直接传入实例，不要在调用 `save()` 前先使用 `.model_dump()`，否则会丢失类型信息。

## 安全写入

`save()` 使用同目录临时文件和原子替换，不再直接使用 `open(path, "w")` 截断目标文件。写入临时文件后会执行 `flush()` 和 `os.fsync()`，再替换目标文件；Windows 使用 `MoveFileExW` 的写穿透替换，其他平台使用 `os.replace()` 并同步目标父目录。

目标文件已经存在时，保存事务会先创建同目录的 `<target>.bak` 前置备份。备份建立过程中不会覆盖既有备份。如果保存开始时发现该备份已经存在，`save()` 会抛出 `EasySaveBackupConflictError`，要求人工检查和处理；不会自动删除、覆盖或恢复备份。

可捕获的写入失败会清理临时文件，并在必要时使用前置备份回退。原子替换成功后，如果删除备份失败，目标文件保持完整的新版本，备份也会保留，同时抛出 `EasySaveBackupCleanupError`；后续 `save()` 会继续因备份存在而阻断。

进程访问冲突、强制终止或断电发生在事务期间时，不依赖 Python 的 `finally` 执行回退。原子替换保证目标文件只能保持完整旧版本或完整新版本，不会留下半截 JSON。遗留 `.bak` 由下一次保存暴露给人工处理；`load()` 不提供已有损坏文件的自动恢复。

同一进程内对同一规范化路径的 `save()`、`load()` 和 `contains()` 使用可重入路径锁。该锁只保证本进程内文件事务不交错，不提供跨进程写入协调，也不解决不同 Loop 持有过期内存对象造成的业务层合并问题。

## 测试方法

在已授权的上游 easysave 环境中运行：

```bash
python -m easysave.__test__
```

测试应覆盖引用图回归、BaseModel/Enum/类型迁移、首次保存、备份冲突、写入失败回退、备份清理失败、临时文件中断和同路径并发保存。当前 Evolve Agent 会话不会自动运行这些校验命令。
