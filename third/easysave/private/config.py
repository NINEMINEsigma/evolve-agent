from __future__ import annotations

from typing import Literal, Type
from pydantic import BaseModel, Field


class EasySaveConfig(BaseModel):
    """
    EasySave configuration
    """
    path: str|None = Field(default=None, description="target file")
    typespace: dict[Type, str]|None = Field(default=None, description="from type to format name")
    namespace: dict[str, Type]|None = Field(default=None, description="from format name to type")
    format_type: Literal["json"] = Field(default="json", description="easysave format")
    is_pretty: bool = Field(default=True, description="is pretty")
    compress_type: Literal["zip"]|None = Field(default=None, description="compress type")
    # encryption_type: Literal["aes"]|None = Field(default=None, description="encryption type")


DefaultConfig = EasySaveConfig()