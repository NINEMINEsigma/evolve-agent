from __future__ import annotations

import importlib
import pkgutil
import traceback
from pathlib import Path
from types import ModuleType
from typing import * # type: ignore


T = TypeVar("T")


class Discovery:
    def log(self, level:str, message:str) -> None:
        pass

    def discover(
        self, 
        root: ModuleType,
        module_fn:Callable[[ModuleType], None],
        ) -> None:
        # 根包 __init__ 中直接定义的实例
        module_fn(root)
        # 所有子模块中定义的实例
        def on_walk_error(module_name: str) -> None:
            self.log("error", f"Failed to walk into subpackage: {module_name}")
        for module_info in pkgutil.walk_packages(
            root.__path__, 
            prefix=f"{root.__name__}.",
            onerror=on_walk_error,
            ):
            module = self.safe_import_module(module_info.name)
            if module is not None:
                module_fn(module)

    def collect_vars_from_discover_package(
        self, 
        root: ModuleType, 
        typen: type[T],
        ) -> list[T]:
        result: list[T] = []
        seen: set[int] = set()
        def module_fn(module: ModuleType) -> None:
            result.extend(self.collect_vars_from_module(module, typen=typen, seen=seen))
        self.discover(root, lambda module: module_fn(module))
        return result

    def import_module(self, module_name: str) -> ModuleType:
        return importlib.import_module(module_name)

    def safe_import_module(self, module_name: str) -> ModuleType|None:
        try:
            return self.import_module(module_name)
        except Exception as e:
            em = f"Failed to import {module_name}: {traceback.format_exception(type(e), e, e.__traceback__)}"
            self.log("error", em)
            return None

    def collect_vars_from_module(
        self, 
        module: ModuleType, 
        typen: type[T],
        seen: set[int],
        ) -> list[T]:
        result: list[T] = []
        for value in vars(module).values():
            if isinstance(value, typen) and id(value) not in seen:
                seen.add(id(value))
                result.append(value)
        return result
