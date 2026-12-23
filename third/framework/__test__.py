import random
from core.framework.architecture import (
    Architecture,
    System,
    Component,
)
from typing import * # type: ignore


test_data = []


class Base(System):
    def __init__(self, dependencies: Iterable[type[System]] = []) -> None:
        super().__init__(dependencies)

    @override
    def virtual_awake(self) -> None:
        test_data.append(self.__class__.__name__)
        return super().virtual_awake()

    @override
    def virtual_shotdown(self) -> None:
        test_data.append(self.__class__.__name__)
        return super().virtual_shotdown()


class A(Base):
    pass


class B(Base):
    def __init__(self) -> None:
        super().__init__([A])


class C(Base):
    def __init__(self) -> None:
        super().__init__([A, B])

    def ensure_awake(self) -> None:
        assert self.is_awake, "bad awake"
        s = ["A","B","C"]
        assert any(
            test_data[i]!=s[i] for i in range(0,len(s))
            ) == False, "bad dependencies"

    def ensure_shoudown(self) -> None:
        assert self.is_awake==False, "bad shoudown"
        s = ["A","B","C","C","B","A"]
        assert any(
            test_data[i]!=s[i] for i in range(0,len(s))
            ) == False, "bad dependencies"


def test_dependencies():
    c = C()
    s = [A(), B(), c]
    s = sorted(s, key=lambda x:random.random())
    for i in s:
        Architecture.get().register(i)
    c.ensure_awake()
    Architecture.get().shoudown_system(A)
    c.ensure_shoudown()


if __name__ == "__main__":
    test_dependencies()