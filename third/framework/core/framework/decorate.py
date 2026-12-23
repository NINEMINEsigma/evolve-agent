from __future__ import annotations

from typing import * # type: ignore
from functools import wraps

def virtualmethod(func):
    '''
    Decorator to mark a method as virtual.
    '''
    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)
    return wrapper


def not_directly_callable(func):
    '''
    Decorator to mark a method as not directly callable.
    '''
    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)
    return wrapper


__all__ = ["virtualmethod", "not_directly_callable"]