import zipfile
from typing import * # type: ignore
import json
from io import BytesIO

from .config import EasySaveConfig
from .token import compress_token


def raw_write_all_data(all_data: dict, config: EasySaveConfig) -> bytes:
    serialized = json.dumps(
        all_data,
        ensure_ascii=False,
        indent=4 if config.is_pretty else None,
    ).encode("utf-8")
    if config.compress_type == "zip":
        buffer = BytesIO()
        with zipfile.ZipFile(
            buffer, "w", 
            compression=zipfile.ZIP_DEFLATED
            ) as archive:
            archive.writestr(compress_token, serialized)
        return buffer.getvalue()
    return serialized