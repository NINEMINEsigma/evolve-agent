from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import zipfile

import pytest
from . import (
    EasySaveBackupCleanupError,
    EasySaveBackupConflictError,
    EasySaveConfig,
    contains,
    load,
    raw_load,
    raw_save,
    save,
)


def do_test_save() -> dict:
    a = {0:1, 2:None}
    a[2] = a
    b = {"3":a, 4:None}
    b[4] = b
    c = [5,"6",a]
    d = (7,"8",a,b,c)
    e = {9,99,9}
    f = {
        "a":a,
        "b":b,
        "c":c,
        "d":d,
        "e":e,
    }
    value = raw_save(f)
    print(value)
    return value


def test_save() -> None:
    value = do_test_save()
    assert value is not None

def test_load() -> None:
    value = raw_load(do_test_save())
    a = value["a"]
    b = value["b"]
    c = value["c"]
    d = value["d"]
    e = value["e"]
    assert a[0] == 1
    assert a[2] == a
    assert b["3"] == a
    assert b[4] == b
    assert c[0] == 5
    assert c[1] == "6"
    assert c[2] == a
    assert d[0] == 7
    assert d[1] == "8"
    assert d[2] == a
    assert d[3] == b
    assert d[4] == c
    assert len(e) == 2

# ---------------------------------------------------------------------------
# 普通类：含 property（读写+只读）和成员方法
# ---------------------------------------------------------------------------
class RegularClass:
    def __init__(self, a: int = 0, b: str = ""):
        self.a = a
        self.b = b
        self._secret = None

    @property
    def secret(self):
        return self._secret

    @secret.setter
    def secret(self, value):
        self._secret = value

    @property
    def computed(self) -> str:
        return f"{self.a}:{self.b}"

    def sum_len(self) -> int:
        return self.a + (len(self.b) if isinstance(self.b, str) else 0)


def test_custom_class() -> None:
    obj = RegularClass(a=3, b="abc")
    obj.secret = 42
    saved = raw_save(obj)
    assert saved is not None

    loaded = raw_load(saved)
    assert isinstance(loaded, RegularClass)
    assert loaded.a == 3
    assert loaded.b == "abc"
    assert loaded._secret == 42
    # property 可用
    assert loaded.secret == 42
    assert loaded.computed == "3:abc"
    # 成员方法可用
    assert loaded.sum_len() == 6
    # 空值也能正常走
    empty = RegularClass()
    saved2 = raw_save(empty)
    loaded2 = raw_load(saved2)
    assert loaded2.a == 0
    assert loaded2.b == ""
    assert loaded2.computed == "0:"


# ---------------------------------------------------------------------------
# Pydantic BaseModel：含 property 和成员方法
# ---------------------------------------------------------------------------
from pydantic import BaseModel


class MyModel(BaseModel):
    x: int = 0
    y: str = ""

    @property
    def label(self) -> str:
        return f"{self.x}-{self.y}"

    def product(self) -> int:
        return self.x * (len(self.y) if isinstance(self.y, str) else 1)


def test_base_model() -> None:
    obj = MyModel(x=5, y="test")
    saved = raw_save(obj)
    assert saved is not None

    loaded = raw_load(saved)
    assert isinstance(loaded, MyModel)
    assert loaded.x == 5
    assert loaded.y == "test"
    # property 可用
    assert loaded.label == "5-test"
    # 成员方法可用
    assert loaded.product() == 20
    # 空值
    empty = MyModel()
    saved2 = raw_save(empty)
    loaded2 = raw_load(saved2)
    assert loaded2.x == 0
    assert loaded2.y == ""
    assert loaded2.label == "0-"


# ---------------------------------------------------------------------------
# 枚举类型：str 派生 Enum 与 IntFlag
# ---------------------------------------------------------------------------
from enum import Enum, IntFlag


class StrRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


class Permission(IntFlag):
    READ = 1
    WRITE = 2
    ALL = READ | WRITE


class EnumModel(BaseModel):
    role: StrRole
    permission: Permission


def test_str_enum() -> None:
    saved = raw_save(StrRole.USER)
    loaded = raw_load(saved)
    assert isinstance(loaded, StrRole)
    assert loaded == StrRole.USER
    assert loaded == "user"


def test_int_flag() -> None:
    saved = raw_save(Permission.ALL)
    loaded = raw_load(saved)
    assert isinstance(loaded, Permission)
    assert loaded == Permission.ALL
    assert int(loaded) == 3


def test_enum_in_pydantic_model() -> None:
    obj = EnumModel(role=StrRole.ASSISTANT, permission=Permission.READ)
    saved = raw_save(obj)
    loaded = raw_load(saved)
    assert isinstance(loaded, EnumModel)
    assert isinstance(loaded.role, StrRole)
    assert loaded.role == StrRole.ASSISTANT
    assert isinstance(loaded.permission, Permission)
    assert loaded.permission == Permission.READ


def test_enum_shared_reference() -> None:
    role = StrRole.USER
    obj = {"first": role, "second": role}
    saved = raw_save(obj)
    loaded = raw_load(saved)
    assert isinstance(loaded["first"], StrRole)
    assert isinstance(loaded["second"], StrRole)
    assert loaded["first"] == loaded["second"] == StrRole.USER




# ---------------------------------------------------------------------------
# EasySaveConfig：自定义类型格式与兼容性映射
# ---------------------------------------------------------------------------
class LegacySettings(BaseModel):
    name: str


class CurrentSettings(BaseModel):
    name: str
    enabled: bool = False


def test_custom_type_format_round_trip() -> None:
    config = EasySaveConfig(
        typespace={dict: "mapping", LegacySettings: "settings.v1"},
        namespace={"mapping": dict, "settings.v1": LegacySettings},
    )
    value = {"name": "example"}

    saved = raw_save(value, config=config)

    assert saved is not None
    assert saved["__root"]["__type"] == "mapping"
    assert saved["__root"]["__value"]["name"] == "example"
    loaded = raw_load(saved, config=config)
    assert loaded == value


def test_custom_type_namespace_supports_persisted_type_migration() -> None:
    write_config = EasySaveConfig(typespace={LegacySettings: "settings.v1"})
    saved = raw_save(LegacySettings(name="old"), config=write_config)

    # 旧格式名继续保留，但把它解析为新的持久化类型。
    read_config = EasySaveConfig(namespace={"settings.v1": CurrentSettings})
    loaded = raw_load(saved, config=read_config)

    assert isinstance(loaded, CurrentSettings)
    assert loaded.name == "old"
    assert loaded.enabled is False


def test_save_load_and_contains_accept_easy_save_config(tmp_path) -> None:
    path = tmp_path / "values.json"
    config = EasySaveConfig(path=str(path), is_pretty=False)

    save("value", config, {"message": "你好"})

    assert contains("value", config)
    assert load("value", config) == {"message": "你好"}
    assert "\\n" not in path.read_text(encoding="utf-8")


def test_save_load_and_contains_support_zip_compression(tmp_path) -> None:
    path = tmp_path / "values.zip"
    config = EasySaveConfig(path=str(path), compress_type="zip")

    save("value", config, {"message": "你好", "items": list(range(100))})

    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == ["easysave.json"]
        assert b'"value"' in archive.read("easysave.json")

    assert contains("value", config)
    assert load("value", config) == {"message": "你好", "items": list(range(100))}


def test_zip_save_can_update_existing_zip_file(tmp_path) -> None:
    path = tmp_path / "values.zip"
    config = EasySaveConfig(path=str(path), compress_type="zip")

    save("first", config, 1)
    save("second", config, 2)

    assert load("first", config) == 1
    assert load("second", config) == 2
    assert not Path(f"{path}.bak").exists()


def test_zip_file_requires_zip_config(tmp_path) -> None:
    path = tmp_path / "values.zip"
    zip_config = EasySaveConfig(path=str(path), compress_type="zip")
    plain_config = EasySaveConfig(path=str(path))

    save("value", zip_config, 1)

    with pytest.raises((UnicodeDecodeError, ValueError, zipfile.BadZipFile)):
        load("value", plain_config)



    config = EasySaveConfig()

    with pytest.raises(ValueError, match="Path is not set"):
        save("value", config, "data")
    with pytest.raises(ValueError, match="Path is not set"):
        load("value", config)
    with pytest.raises(ValueError, match="Path is not set"):
        contains("value", config)



def test_safe_save_removes_backup_after_success(tmp_path) -> None:
    path = tmp_path / "values.json"
    save("value", str(path), {"version": 1})
    save("value", str(path), {"version": 2})

    assert load("value", str(path)) == {"version": 2}
    assert not Path(f"{path}.bak").exists()


def test_save_rejects_existing_backup(tmp_path) -> None:
    path = tmp_path / "values.json"
    save("value", str(path), {"version": 1})
    backup = Path(f"{path}.bak")
    backup.write_text("manual-review", encoding="utf-8")

    with pytest.raises(EasySaveBackupConflictError):
        save("value", str(path), {"version": 2})

    assert load("value", str(path)) == {"version": 1}
    assert backup.read_text(encoding="utf-8") == "manual-review"


def test_save_failure_restores_previous_file(tmp_path, monkeypatch) -> None:
    path = tmp_path / "values.json"
    save("value", str(path), {"version": 1})

    def fail_replace(source, target):
        raise OSError("injected replace failure")

    monkeypatch.setattr("easysave.replace_atomic", fail_replace)
    with pytest.raises(OSError, match="injected replace failure"):
        save("value", str(path), {"version": 2})

    assert load("value", str(path)) == {"version": 1}
    assert not Path(f"{path}.bak").exists()


def test_cleanup_failure_keeps_new_file_and_backup(tmp_path, monkeypatch) -> None:
    path = tmp_path / "values.json"
    save("value", str(path), {"version": 1})
    original_unlink = Path.unlink

    def fail_backup_cleanup(self, *args, **kwargs):
        if self == Path(f"{path}.bak"):
            raise OSError("injected backup cleanup failure")
        return original_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_backup_cleanup)
    with pytest.raises(EasySaveBackupCleanupError):
        save("value", str(path), {"version": 2})

    assert load("value", str(path)) == {"version": 2}
    assert Path(f"{path}.bak").exists()


def test_same_path_saves_are_serialized(tmp_path) -> None:
    path = tmp_path / "values.json"
    save("initial", str(path), 0)

    def write_value(value: int) -> None:
        save(f"value-{value}", str(path), value)

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(write_value, range(4)))

    assert all(contains(f"value-{value}", str(path)) for value in range(4))


if __name__ == "__main__":
    pytest.main([__file__])
