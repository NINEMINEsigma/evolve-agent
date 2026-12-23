"""architecture 的原生异步版本，独立于同步版的系统注册表与单例。

生命周期、信号和持久化钩子必须实现为 async 方法；纯内存查询及组件管理
保持同步。依赖系统先完成唤醒，随后才唤醒依赖它的系统；信号和持久化操作
也按依赖顺序逐个等待，不创建后台任务，异常和取消直接传播。

同一个 Architecture 的注册、注销和级联关闭应由调用方串行调用，并发或
在生命周期钩子内重入这些操作会立即报错。调用方还需保证信号、存取操作
执行期间不注销其使用的系统。生命周期失败后应丢弃该架构，不自动回滚
或重试。组件初始化仍是显式操作，add_component 不自动调用 init_component。
保留同步版的 shotdown / shoudown_system 拼写，以便迁移现有调用。
"""

from __future__ import annotations

from abc import ABC
from collections.abc import Callable, Iterable
from typing import Any, TypeVar, cast

from .architecture import DataModel, Signal


singleton_architecture: Architecture | None = None


class Component(ABC):
    def __init__(self, name: str | None = None) -> None:
        self.name = name or self.__class__.__name__.replace(" ", "_").strip()
        self.__meta_parent_system: System | None = None
        self.component_data_model: DataModel | None = None

    async def init_component(self) -> None:
        """由子类实现异步初始化，由调用方显式等待。"""
        pass

    @property
    def parent_system(self) -> System | None:
        return self.__meta_parent_system

    def _set_parent_system(self, parent_system: System | None) -> None:
        """仅由 System.add_component / remove_component 调用。"""
        if self.__meta_parent_system is not None and parent_system is not None:
            raise RuntimeError("Parent system already set")
        self.__meta_parent_system = parent_system

    def move_to_head(self) -> None:
        if self.parent_system is None:
            raise RuntimeError("system is not setup")
        self.parent_system._move_component_to_head(self)

    def move_to_tail(self) -> None:
        if self.parent_system is None:
            raise RuntimeError("system is not setup")
        self.parent_system._move_component_to_tail(self)


class PersistentComponent(Component):
    async def store(self, data: list[Component], **kwargs: Any) -> None:
        """由子类实现异步存储。"""
        raise NotImplementedError

    async def retrieve(self, **kwargs: Any) -> list[Component]:
        """由子类实现异步读取，返回组件列表而非异步迭代器。"""
        raise NotImplementedError


class System(ABC):
    def __init__(self, dependencies: Iterable[type[System]] = ()) -> None:
        self.__meta_dependencies: frozenset[type[System]] = frozenset(dependencies)
        self.__meta_components: list[Component] = []
        self.__meta_system_slot: type | None = None
        self.__meta_architecture: Architecture | None = None
        self.__is_awake = False

    @property
    def system_slot(self) -> type | None:
        return self.__meta_system_slot

    def _set_system_slot(self, system_slot: type | None) -> None:
        """仅由架构生命周期调用。"""
        if self.__meta_system_slot is not None and system_slot is not None:
            raise RuntimeError("System slot already set, cannot set again")
        self.__meta_system_slot = system_slot

    @property
    def is_awake(self) -> bool:
        return self.__is_awake

    def __bool__(self) -> bool:
        return self.is_awake

    def get_system(self, system: type[SystemT]) -> SystemT:
        return self.architecture.get_system(system)

    def has_system(self, system: type[SystemT]) -> bool:
        return self.architecture.has_system(system) is not None

    @property
    def architecture(self) -> Architecture:
        if self.__meta_architecture is None:
            raise RuntimeError("System not registed")
        return self.__meta_architecture

    def _set_architecture(self, architecture: Architecture | None) -> None:
        """仅由架构生命周期调用。"""
        if self.__meta_architecture is not None and architecture is not None:
            raise RuntimeError("Architecture already set, cannot set again")
        self.__meta_architecture = architecture

    @property
    def dependencies(self) -> frozenset[type[System]]:
        """所有依赖完成注册与唤醒后，当前系统才会被唤醒。"""
        return self.__meta_dependencies

    @property
    def system_components(self) -> list[Component]:
        return list(self.__meta_components)

    def _move_component_to_head(self, component: Component) -> None:
        if component not in self.__meta_components:
            return
        self.__meta_components.remove(component)
        self.__meta_components.insert(0, component)

    def _move_component_to_tail(self, component: Component) -> None:
        if component not in self.__meta_components:
            return
        self.__meta_components.remove(component)
        self.__meta_components.append(component)

    def seek_components(self, pr: Callable[[Component], bool]) -> list[Component]:
        return [component for component in self.__meta_components if pr(component)]

    def seek_component(
        self,
        *,
        pr: Callable[[Component], bool] | None = None,
        name: str | None = None,
        typen: type | None = None,
    ) -> Component | None:
        for component in self.__meta_components:
            if (
                (pr and pr(component))
                or (name and component.name == name)
                or (typen and isinstance(component, typen))
            ):
                return component
        return None

    def add_component(self, component: Component) -> None:
        if isinstance(component, PersistentComponent) and any(
            isinstance(existing, PersistentComponent)
            for existing in self.__meta_components
        ):
            raise RuntimeError("Has StoreComponent in the System")
        component._set_parent_system(self)
        self.__meta_components.append(component)

    def remove_component(self, component: Component) -> None:
        self.__meta_components.remove(component)
        component._set_parent_system(None)

    @property
    def persistent_component(self) -> PersistentComponent | None:
        return cast(
            PersistentComponent | None,
            self.seek_component(typen=PersistentComponent),
        )

    async def catch_signal(self, signal: Signal) -> None:
        """由子类实现异步信号处理。"""
        pass

    async def virtual_awake(self) -> None:
        """唤醒钩子；覆写此方法，不直接调用或覆写 awake。"""
        pass

    async def awake(self) -> None:
        """由 Architecture.register 等待调用，钩子成功后才标记已唤醒。"""
        if self.__is_awake:
            return
        await self.virtual_awake()
        self.__is_awake = True

    async def virtual_shotdown(self) -> None:
        """关闭钩子；与同步版一致，调用时系统已解除架构绑定。"""
        pass

    async def shotdown(self) -> None:
        """由架构注销或级联关闭调用，不应直接调用或覆写。"""
        if not self.__is_awake:
            return
        self._set_system_slot(None)
        self._set_architecture(None)
        self.__is_awake = False
        await self.virtual_shotdown()


SystemT = TypeVar("SystemT", bound=System)


def get_architecture() -> Architecture:
    """取得异步版独立单例；创建对象本身无需等待。"""
    global singleton_architecture
    if singleton_architecture is None:
        singleton_architecture = Architecture()
    return singleton_architecture


class Architecture:
    def __init__(self) -> None:
        self.__meta_lazy_systems: dict[type, System] = {}
        self.__meta_systems: dict[type, System] = {}
        self.__lifecycle_busy = False

    @staticmethod
    def get() -> Architecture:
        return get_architecture()

    def _begin_lifecycle(self) -> None:
        # await 会让出执行权；在修改注册表前拒绝并发或重入的生命周期操作。
        if self.__lifecycle_busy:
            raise RuntimeError("Architecture lifecycle operation already in progress")
        self.__lifecycle_busy = True

    async def _update_lazy_registered(self) -> None:
        """逐个完成唤醒，避免 await 期间将未就绪依赖视为可用。"""
        while True:
            ready = next(
                (
                    (system_type, system)
                    for system_type, system in self.__meta_lazy_systems.items()
                    if all(
                        dep in self.__meta_systems
                        and self.__meta_systems[dep].is_awake
                        for dep in system.dependencies
                    )
                ),
                None,
            )
            if ready is None:
                return
            system_type, system = ready
            system._set_system_slot(system_type)
            system._set_architecture(self)
            del self.__meta_lazy_systems[system_type]
            self.__meta_systems[system_type] = system
            await system.awake()

    async def register(
        self,
        system: SystemT,
        *,
        system_type: type[SystemT] | None = None,
    ) -> bool:
        self._begin_lifecycle()
        try:
            if system_type is None:
                system_type = type(system)
            if (
                system_type in self.__meta_systems
                or system_type in self.__meta_lazy_systems
            ):
                return False
            self.__meta_lazy_systems[system_type] = system
            await self._update_lazy_registered()
            return True
        finally:
            self.__lifecycle_busy = False

    async def unregister(self, system: type[SystemT]) -> bool:
        self._begin_lifecycle()
        try:
            if system in self.__meta_lazy_systems:
                del self.__meta_lazy_systems[system]
                return True
            if system not in self.__meta_systems:
                return False
            if any(system in s.dependencies for s in self.__meta_systems.values()):
                return False
            system_instance = self.__meta_systems.pop(system)
            await system_instance.shotdown()
            return True
        finally:
            self.__lifecycle_busy = False

    async def shoudown_system(self, system: type[SystemT]) -> bool:
        """先关闭依赖当前系统的系统，再关闭当前系统。"""
        self._begin_lifecycle()
        try:
            return await self._shoudown_system(system)
        finally:
            self.__lifecycle_busy = False

    async def _shoudown_system(self, system: type[SystemT]) -> bool:
        if system in self.__meta_lazy_systems:
            del self.__meta_lazy_systems[system]
            return True
        if system not in self.__meta_systems:
            return False
        for system_type, dependent in list(self.__meta_systems.items()):
            if system in dependent.dependencies:
                await self._shoudown_system(system_type)
        # 菱形依赖的共享下游可能已在前一次递归中移除；递归入口负责判定。
        system_instance = self.__meta_systems.pop(system)
        await system_instance.shotdown()
        return True

    def has_system(self, system: type[SystemT]) -> SystemT | None:
        """返回已注册或等待依赖的实例，不保证实例已完成唤醒。"""
        if system in self.__meta_systems:
            return cast(SystemT, self.__meta_systems[system])
        if system in self.__meta_lazy_systems:
            return cast(SystemT, self.__meta_lazy_systems[system])
        return None

    def get_system(self, system: type[SystemT]) -> SystemT:
        """只返回已完成唤醒的系统。"""
        system_instance = self.has_system(system)
        if system_instance is None:
            raise RuntimeError(
                f"System {system} is not registered or will not be registered"
            )
        if not system_instance.is_awake:
            raise RuntimeError(f"System {system} is not awake")
        return system_instance

    def _get_system_stack(self) -> list[System]:
        """按注册槽位遍历依赖，仅包含已唤醒系统，依赖在前。"""
        system_stack: list[System] = []
        visited: set[type] = set()

        def visit(system_type: type) -> None:
            if system_type in visited:
                return
            visited.add(system_type)
            system = self.__meta_systems[system_type]
            if not system.is_awake:
                return
            for dep_type in system.dependencies:
                if dep_type in self.__meta_systems:
                    visit(dep_type)
            system_stack.append(system)

        for system_type in self.__meta_systems:
            visit(system_type)
        return system_stack

    async def send_signal(self, signal: Signal) -> None:
        for system in self._get_system_stack():
            await system.catch_signal(signal)

    async def store(self, **kwargs: Any) -> None:
        for system in self._get_system_stack():
            store_component = system.persistent_component
            if store_component is not None:
                data = [
                    component
                    for component in system.system_components
                    if not isinstance(component, PersistentComponent)
                ]
                await store_component.store(data, **kwargs)

    async def retrieve(self, **kwargs: Any) -> None:
        for system in self._get_system_stack():
            retrieve_component = system.persistent_component
            if retrieve_component is not None:
                for component in await retrieve_component.retrieve(**kwargs):
                    if isinstance(component, PersistentComponent):
                        continue
                    system.add_component(component)


__all__ = [
    "get_architecture",
    "Architecture",
    "System",
    "Component",
    "PersistentComponent",
    "DataModel",
    "Signal",
]
