from enum import Enum
from typing import * # type: ignore

from .util import seek_fields


def build_ref_count(data: Any) -> dict[int, tuple[int, Any]]:
    ref_count = {}
    queue = []
    slow_queue = [data]
    temp_0 = (0,)
    while slow_queue:
        queue = slow_queue
        slow_queue = []
        while queue:
            item = queue.pop(0)
            # None 是单例，不能作为共享对象写出引用；当作标量直接内联。
            if item is None or isinstance(item, (int, float, str, bool)) or ref_count.get(id(item), temp_0)[0] > 1:
                continue
            elif isinstance(item, Enum):
                ref_count[id(item)] = (ref_count.get(id(item), temp_0)[0] + 1, item)
            elif isinstance(item, (list, set)):
                ref_count[id(item)] = (ref_count.get(id(item), temp_0)[0] + 1, item)
                for i in item:
                    slow_queue.append(i)
            elif isinstance(item, tuple):
                for i in item:
                    slow_queue.append(i)
            elif isinstance(item, dict):
                ref_count[id(item)] = (ref_count.get(id(item), temp_0)[0] + 1, item)
                for k,v in item.items():
                    slow_queue.append(k)
                    slow_queue.append(v)
            else:
                ref_count[id(item)] = (ref_count.get(id(item), temp_0)[0] + 1, item)
                for field in seek_fields(item):
                    if hasattr(item, field):
                        slow_queue.append(getattr(item, field))
    return ref_count
