from typing import Annotated

from pydantic import Field, field_validator

from entity.constant import ALL_AGENTS_CHARACTER_REF_NAME, MOD_FIXATOR_END, MOD_FIXATOR_START, MOD_NAME_PATTERN
from entity.history_type.v1.blocks import TextBlock


class ModTextBlock(TextBlock):
    """Complete guidance and its provenance share the same persistent object."""

    text: str = Field(pattern=r"\S")
    mod_name: str = Field(pattern=MOD_NAME_PATTERN)
    resource_session_id: str = Field(pattern=r"\S")
    visible_characters: tuple[Annotated[str, Field(pattern=r"\S")], ...] = Field(min_length=1)

    @field_validator("visible_characters")
    @classmethod
    def _concrete_audience(cls, names: tuple[str, ...]) -> tuple[str, ...]:
        if ALL_AGENTS_CHARACTER_REF_NAME in names or len(set(names)) != len(names):
            raise ValueError("Mod audience requires distinct concrete character names")
        return names

    def to_text(self) -> str:
        audience = ", ".join(self.visible_characters)
        return (
            f"Mod: {self.mod_name}\nResource main session: {self.resource_session_id}\n"
            f"Audience: {audience}\n\n{self.text}"
        )

    def is_visible_to(self, character_name: str) -> bool:
        return character_name in self.visible_characters

    def as_fixator_text(self) -> str:
        return f"{MOD_FIXATOR_START}\n{self.to_text()}\n{MOD_FIXATOR_END}"
