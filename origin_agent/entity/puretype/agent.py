from typing import Literal

from pydantic import BaseModel, Field

from .llm import LLMProfile
from .soul import MainAgentIdentity

# ---------------------------------------------------------------------------
# Runtime Agent Types
# ---------------------------------------------------------------------------

class AgentProfile(BaseModel):
    """Runtime character prompts and an optional fixed model Profile."""

    character_name: str
    system_prompts: list[str]
    llm_profile: LLMProfile | None = None


class SubRuntimeContext(BaseModel):
    """Read-only startup material; the complete Profile is owned by this instance."""

    llm_profile: LLMProfile
    system_prompts: list[str]
    tool_timeout: int = 30


class CharacterProfile(BaseModel):
    """从角色目录动态解析出的子Agent档案。"""

    name: str
    """角色目录名，也是全局唯一的子Agent名称。"""

    character_type: Literal["roleplay", "task"]
    """角色目录所属类型。"""

    directory_path: str
    """角色目录的逻辑路径。"""

    profile_path: str
    """角色档案文件的逻辑路径。"""

    system_prompt: str = ""
    """profile.md的完整正文。"""

    system_prompt_paths: list[str] = Field(default_factory=list)
    """profile.md.meta的[profile]字段声明的附加系统提示词逻辑路径。"""

    system_prompts: list[str] = Field(default_factory=list)
    """按声明顺序加载的系统提示词正文，首项通常来自profile.md。"""

    metadata: dict[str, str] = Field(default_factory=dict)
    """profile.md.meta解析后的元数据。"""

    description: str = ""
    """profile.md.meta中[description]字段的简介正文，保留内部换行。"""

    llm_profile_name: str = ""
    """profile.md.meta中引用的LLM Profile名称。"""

    llm_profile: LLMProfile | None = None
    """当前LLM Profile根对象中的实例引用，不用于持久化。"""

    error: str | None = None
    """档案不可用时的可展示错误。"""


class CharacterAvatarEntry(BaseModel):
    """单个角色的头像映射条目；avatar_url 为空表示无有效头像。"""

    name: str
    """角色名（主Agent当前角色名或子Agent目录名）。"""

    avatar_path: str = ""
    """元数据 [avatar] 声明的逻辑路径；未声明为空串。"""

    avatar_url: str | None = None
    """经 /files 前缀拼出的头像 URL；校验未通过时为 None。"""

    error: str | None = None
    """头像声明存在但校验失败时的可展示错误。"""


class CharacterAvatarsResponse(BaseModel):
    """GET /api/characters/avatars 的响应体。"""

    session_id: str
    identity: MainAgentIdentity

    main: CharacterAvatarEntry
    """主Agent头像条目。"""

    characters: list[CharacterAvatarEntry] = Field(default_factory=list)
    """全部子Agent角色条目（含重名与无效条目，由前端处理）。"""


class CharacterProfileEntry(BaseModel):
    """GET /api/characters/profiles 的单个角色档案脱敏条目。"""

    name: str
    """角色目录名，也是全局唯一的子Agent名称。"""

    character_type: Literal["roleplay", "task"]
    """角色目录所属类型。"""

    directory_path: str
    """角色目录的逻辑路径。"""

    profile_path: str
    """角色档案文件 profile.md 的逻辑路径。"""

    system_prompt: str = ""
    """profile.md 的完整正文（按 discover() 读取结果原样返回）。"""

    system_prompt_paths: list[str] = Field(default_factory=list)
    """profile.md.meta [profile] 声明的附加提示词逻辑路径（未对齐正文列表）。"""

    system_prompts: list[str] = Field(default_factory=list)
    """按加载顺序排列的全部提示词正文；首项通常来自 profile.md。"""

    description: str = ""
    """profile.md.meta [description] 的简介正文，保留内部换行。"""

    llm_profile_name: str = ""
    """profile.md.meta [llm_profile] 引用的 LLM Profile 名称（仅名称，无配置内容）。"""

    profile_available: bool = False
    """档案是否完整可运行（error 为 None 且 Profile 实例存在）。"""

    error: str | None = None
    """档案不可用时的可展示错误。"""


class CharacterProfilesResponse(BaseModel):
    """GET /api/characters/profiles 的响应体。"""

    characters: list[CharacterProfileEntry] = Field(default_factory=list)
    """全部角色档案条目（含重名与无效条目，由前端处理）。"""
