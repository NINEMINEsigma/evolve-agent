from __future__ import annotations

from asyncio import Task
from typing import * # type: ignore
from abc import ABC, abstractmethod
from pydantic import BaseModel as DataModel, Field, PrivateAttr
from pydantic import BaseModel
from .decorate import virtualmethod, not_directly_callable


singleton_architecture: Architecture|None = None


class Signal(BaseModel):
    pass
        

class Component(ABC):
    def __init__(self, name:str|None = None) -> None:
        self.name = name or self.__class__.__name__.replace(" ", "_").strip()
        self.__meta_parent_system: System|None = None
        self.component_data_model:  DataModel|None = None

    @virtualmethod
    def init_component(self) -> None:
        pass

    @property
    def parent_system(self) -> System|None:
        return self.__meta_parent_system
    
    @not_directly_callable
    def _set_parent_system(self, parent_system: System|None) -> None:
        '''
        Don't call this method directly, use System.add_component or System.remove_component instead.
        '''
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
    @virtualmethod
    def store(self, data: list[Component], **kwargs: Any) -> None:
        '''
        To override this method and implement the store logic.
        '''
        raise NotImplementedError

    @virtualmethod
    def retrieve(self, **kwargs: Any) -> list[Component]:
        '''
        To override this method and implement the retrieve logic.
        '''
        raise NotImplementedError


class System(ABC):
    def __init__(self, dependencies: Iterable[type[System]] = []) -> None:
        self.__meta_dependencies: frozenset[type[System]] = frozenset(dependencies)
        self.__meta_components: list[Component] = []
        self.__meta_system_slot: type|None = None
        self.__meta_architecture: Architecture|None = None
        self.__is_awake: bool = False

    @property
    def system_slot(self) -> type|None:
        return self.__meta_system_slot

    @not_directly_callable
    def _set_system_slot(self, system_slot: type|None) -> None:
        '''
        Don't call this method directly, use Architecture.register instead.
        '''
        if self.__meta_system_slot is not None and system_slot is not None:
            raise RuntimeError("System slot already set, cannot set again")
        self.__meta_system_slot = system_slot

    @property
    def is_awake(self) -> bool:
        return self.__is_awake

    def __bool__(self) -> bool:
        return self.is_awake

    def get_system(self, system: type[SystemT]) -> SystemT:
        return self.__meta_architecture.get_system(system)

    def has_system(self, system: type[SystemT]) -> bool:
        return self.__meta_architecture.has_system(system) is not None

    @property
    def architecture(self) -> Architecture:
        if self.__meta_architecture is None:
            raise RuntimeError("System not registed")
        return self.__meta_architecture

    @not_directly_callable
    def _set_architecture(self, architecture: Architecture|None) -> None:
        '''
        Don't call this method directly, use Architecture.register instead.
        '''
        if self.__meta_architecture is not None and architecture is not None:
            raise RuntimeError("Architecture already set, cannot set again")
        self.__meta_architecture = architecture

    @property
    def dependencies(self) -> frozenset[type[System]]:
        '''
        The dependency-system types of the System.

        When dependencies all registered and awake, the System will be awake.
        '''
        return self.__meta_dependencies

    @property
    def system_components(self) -> list[Component]:
        return list(self.__meta_components)

    def _move_component_to_head(self, component:Component) -> None:
        if component not in self.__meta_components:
            return None
        self.__meta_components.remove(component)
        self.__meta_components.insert(0, component)
        
    def _move_component_to_tail(self, component:Component) -> None:
        if component not in self.__meta_components:
            return None
        self.__meta_components.remove(component)
        self.__meta_components.append(component)

    def seek_components(self, pr:Callable[[Component],bool]) -> list[Component]:
        return [c for c in self.__meta_components if pr(c)]

    def seek_component(
        self, 
        *,
        pr: Callable[[Component],bool]|None = None,
        name: str|None = None,
        typen: type|None = None,
        ) -> Component|None:
        result = []
        for c in self.__meta_components:
            if ((pr and pr(c)) or
                (name and c.name == name) or
                (typen and isinstance(c, typen))):
                result.append(c)
        if result:
            return result[0]
        else:
            return None

    def add_component(self, component: Component) -> None:
        if isinstance(component, PersistentComponent) and any(isinstance(c, PersistentComponent) for c in self.__meta_components):
            raise RuntimeError("Has StoreComponent in the System")
        component._set_parent_system(self)
        self.__meta_components.append(component)

    def remove_component(self, component: Component) -> None:
        component._set_parent_system(None)
        self.__meta_components.remove(component)

    @property
    def persistent_component(self) -> PersistentComponent|None:
        return cast(PersistentComponent, self.seek_component(typen=PersistentComponent))

    @virtualmethod
    def catch_signal(self, signal:Signal) -> None:
        '''
        To override this method and implement the signal expect logic
        '''
        pass

    @virtualmethod
    @not_directly_callable
    def virtual_awake(self) -> None:
        '''
        Don't call this method directly, System.awake will call it.

        To override this method and implement the awake logic.
        '''
        pass

    @not_directly_callable
    def awake(self) -> None:
        '''
        When System is registered to the Architecture, it will be called to awake the System.

        Don't call this method directly, use Architecture.register instead.

        Don't override this method, override virtual_awake instead.
        '''
        if self.__is_awake is True:
            return
        self.virtual_awake()
        self.__is_awake = True

    @virtualmethod
    @not_directly_callable
    def virtual_shotdown(self) -> None:
        '''
        Don't call this method directly, System.shotdown will call it.

        To override this method and implement the shotdown logic.
        '''
        pass

    @not_directly_callable
    def shotdown(self) -> None:
        '''
        When System is shotdown/unregister by the Architecture, it will be called to shotdown the System.

        Don't call this method directly, use Architecture.unregister instead.

        Don't override this method, override virtual_shotdown instead.
        '''
        if self.__is_awake is False:
            return
        self._set_system_slot(None)
        self._set_architecture(None)
        self.__is_awake = False
        self.virtual_shotdown()


SystemT = TypeVar("SystemT", bound=System)


def get_architecture() -> Architecture:
    global singleton_architecture
    if singleton_architecture is None:
        singleton_architecture = Architecture()
    return singleton_architecture


class Architecture:
    def __init__(self) -> None:
        self.__meta_lazy_systems: dict[type, System] = {}
        self.__meta_systems: dict[type, System] = {}

    @staticmethod
    def get() -> Architecture:
        return get_architecture()

    @not_directly_callable
    def _update_lazy_registered(self) -> None:
        need_update = True
        real_registered_systems: dict[type, System] = {}
        def one_loop() -> bool:
            stack_need_update = False
            need_to_delete: set[type] = set()
            for system_type, system in self.__meta_lazy_systems.items():
                if all(dep in self.__meta_systems for dep in system.dependencies):
                    self.__meta_systems[system_type] = system
                    real_registered_systems[system_type] = system
                    need_to_delete.add(system_type)
                    stack_need_update = True
            for system_type in need_to_delete:
                del self.__meta_lazy_systems[system_type]
            return stack_need_update
        while need_update:
            need_update = False
            need_update = one_loop()
        for system_type, system in real_registered_systems.items():
            system._set_system_slot(system_type)
            system._set_architecture(self)
            system.awake()

    def register(
        self, 
        system: SystemT, 
        *,
        system_type: type[SystemT]|None = None
        ) -> bool:
        if system_type is None:
            system_type = type(system)
        if system_type in self.__meta_systems or system_type in self.__meta_lazy_systems:
            return False
        self.__meta_lazy_systems[system_type] = system
        self._update_lazy_registered()
        return True

    def unregister(self, system: type[SystemT]) -> bool:
        if system in self.__meta_lazy_systems:
            del self.__meta_lazy_systems[system]
            return True
        if system not in self.__meta_systems:
            return False
        if any(system in s.dependencies for s in self.__meta_systems.values()):
            return False
        system_instance = self.__meta_systems[system]
        del self.__meta_systems[system]
        system_instance.shotdown()
        return True

    def shoudown_system(self, system: type[SystemT]) -> bool:
        if system in self.__meta_lazy_systems:
            del self.__meta_lazy_systems[system]
            return True
        if system not in self.__meta_systems:
            return False
        for sT, s in self.__meta_systems.copy().items():
            if system in s.dependencies:
                self.shoudown_system(sT)
        system_instance = self.__meta_systems[system]
        del self.__meta_systems[system]
        system_instance.shotdown()
        return True

    def has_system(self, system: type[SystemT]) -> SystemT|None:
        '''
        Check if the System is registered or is lazy registered.
        '''
        if system in self.__meta_systems:
            return self.__meta_systems[system]
        if system in self.__meta_lazy_systems:
            return self.__meta_lazy_systems[system]
        return None

    def get_system(self, system: type[SystemT]) -> SystemT:
        '''
        Get the System instance.
        '''
        system_instance = self.has_system(system)
        if system_instance is None:
            raise RuntimeError(f"System {system} is not registered or will not be registered")
        if system_instance.is_awake is False:
            raise RuntimeError(f"System {system} is not awake")
        return system_instance
        
    @not_directly_callable
    def _get_system_stack(self) -> list[System]:
        '''
        Return: 
            list[System] dependencies in forward, high-level system in backward
        '''
        system_stack: list[System] = []
        visited: set[type[System]] = set()
        def visit(system: System) -> None:
            system_type = type(system)
            if system_type in visited:
                return
            visited.add(system_type)
            for dep_type in system.dependencies:
                dep_system = self.__meta_systems.get(dep_type)
                if dep_system is not None:
                    visit(dep_system)
            system_stack.append(system)
        for system in self.__meta_systems.values():
            visit(system)
        return system_stack
    
    def send_signal(self, signal:Signal) -> None:
        systems = self._get_system_stack()
        for system in systems:
            system.catch_signal(signal)

    def store(self, **kwargs: Any) -> None:
        system_stack: list[System] = self._get_system_stack()
        for system in system_stack:
            store_component = system.persistent_component
            if store_component is not None:
                data = [c for c in system.system_components if not isinstance(c, PersistentComponent)]
                store_component.store(data, **kwargs)

    def retrieve(self, **kwargs: Any) -> None:
        system_stack: list[System] = self._get_system_stack()
        for system in system_stack:
            retrieve_component = system.persistent_component
            if retrieve_component is not None:
                for component in retrieve_component.retrieve(**kwargs):
                    if isinstance(component, PersistentComponent):
                        continue
                    system.add_component(component)


__all__ = ["Architecture", "System", "Component", "PersistentComponent", "DataModel", "Signal"]