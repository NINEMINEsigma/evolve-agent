from __future__ import annotations
from typing import * # type: ignore
from abc import ABC, abstractmethod
from .framework.async_architecture import (
    Component as AsyncComponent,  
    System as AsyncSystem, 
)
from .framework.architecture import (
    Component,  
    System, 
    DataModel
)

class BaseLoggerComponent:
    @abstractmethod
    def log(self, level:str, message:str) -> None:
        ...

    def shotdown(self) -> None:
        pass

    
class BaseLogger:
    def base_logger_log(
        self, 
        system_components: Sequence[BaseLoggerComponent], 
        level:str, 
        message:str
        ) -> None:
        for logger in system_components:
            logger.log(level, message)

    def base_logger_shotdown(
        self,
        system_components: Sequence[BaseLoggerComponent]
        ) -> None:
        for logger in system_components:
            logger.shotdown()