from typing import *
import importlib
import inspect
import types

from .token import ref_token, root_token
from .config import EasySaveConfig, DefaultConfig


def wrapper_ref(data:object, root_data:object, hash_id:dict[int, int]) -> str:
    if id(root_data) not in hash_id:
        hash_id[id(root_data)] = root_token
    if id(data) not in hash_id:
        hash_id[id(data)] = len(hash_id)
    return f"{ref_token}::{hash_id[id(data)]}"


def unwrapper_ref(ref:str, refs:dict[str, Any]) -> tuple[Literal[True], object]|tuple[Literal[False], str]:
    if ref.startswith(ref_token):
        return (True, refs[ref.split("::")[1]]) # type: ignore
    return (False, ref)


def type_format(typen:type, config:EasySaveConfig = DefaultConfig) -> str:
    if config.typespace and typen in config.typespace:
        return config.typespace[typen]
    return f"{typen.__module__}, {typen.__name__}"


def load_type_from_format_str(format_str:str, config:EasySaveConfig = DefaultConfig) -> type:
    if config.namespace and format_str in config.namespace:
        return config.namespace[format_str]
    module_name, class_name = (x.strip() for x in format_str.split(","))
    module = importlib.import_module(module_name)
    return getattr(module, class_name)


def seek_fields(data:object) -> list[str]:
    if hasattr(data, "__pydantic_validator__"):
        from pydantic import BaseModel
        if isinstance(data, BaseModel):
            return list(type(data).__pydantic_fields__.keys())
    return list(i for i in dir(data) if (
        not i.startswith("__") and 
        not isinstance(inspect.getattr_static(data, i), (property, types.FunctionType))
        ))