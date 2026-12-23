import zipfile
from pathlib import Path
from typing import * # type: ignore
import json

from .config import EasySaveConfig
from .token import compress_token


def raw_read_zip_data(path: str) -> dict:
    with zipfile.ZipFile(path, "r") as archive:
        return json.loads(archive.read(compress_token).decode("utf-8"))


def raw_read_json_data(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as stream:
        return json.load(stream)


def raw_read_all_data(path: str | Path, config: EasySaveConfig) -> dict:
    if config.compress_type == "zip":
        result = raw_read_zip_data(str(path))
    else:
        result = raw_read_json_data(str(path))
    if not isinstance(result, dict):
        raise TypeError(f"EasySave file must contain a JSON object: {path}")
    return result