"""Prepare keyword-triggered mod extensions and the corresponding History registry."""

from collections.abc import Mapping, Sequence
import json
from pathlib import Path

from abstract.mods.loader import match_mod_keywords, read_mod_documents, resolve_related_names
from abstract.mods.render import render_mod_document
from entity.constant import ALL_AGENTS_CHARACTER_REF_NAME, MOD_MAX_RENDERED_BYTES
from entity.error import ModBudgetExceededError
from entity.history_type import ContextExtensionBlock, ExtensionMode, HistoryMessage, TextBlock, UserMessage
from entity.puretype import ModCatalog, ModRenderContext
from entity.puretype_after import ModMessageReplacement
from llm_clients.message_view import message_suffixes


def user_message_texts(message: HistoryMessage) -> tuple[str, ...]:
    if not isinstance(message, UserMessage):
        return ()
    return tuple(block.text for block in message.content if isinstance(block, TextBlock))


def prepare_mod_replacements(
    messages: Sequence[HistoryMessage], *, root: Path, catalog: ModCatalog, render_context: ModRenderContext,
    characters: Sequence[str], mod_load: Mapping[str, Sequence[str]],
) -> tuple[list[ModMessageReplacement], dict[str, list[str]]]:
    candidate = {character: list(names) for character, names in mod_load.items()}
    actual_characters = tuple(dict.fromkeys(name for name in characters if name != ALL_AGENTS_CHARACTER_REF_NAME))
    planned: list[tuple[int, UserMessage, list[str]]] = []
    needed: dict[str, None] = {}
    for index, message in enumerate(messages):
        if not isinstance(message, UserMessage) or message.mod_keywords_processed:
            continue
        audience = [name for name in actual_characters if message.is_visible_to(name)]
        roots = match_mod_keywords(catalog, user_message_texts(message))
        selected: list[str] = []
        if audience and roots:
            for name in resolve_related_names(catalog, roots):
                if name not in roots and all(name in candidate.get(character, ()) for character in audience):
                    continue
                selected.append(name)
                needed[name] = None
                for character in audience:
                    loaded = candidate.setdefault(character, [])
                    if name not in loaded:
                        loaded.append(name)
        planned.append((index, message, selected))
    documents = read_mod_documents(root, catalog, tuple(needed)) if needed else ()
    rendered = {item.metadata.name: render_mod_document(item, render_context) for item in documents}
    replacements: list[ModMessageReplacement] = []
    encoded_bytes = 0
    for index, message, selected in planned:
        blocks = [ContextExtensionBlock(mode=ExtensionMode.Mod, tag=name, text=rendered[name]) for name in selected]
        if blocks:
            added = message.model_copy(update={"context_extensions": blocks})
            fixed, _ = message_suffixes(added)
            encoded_bytes += len(json.dumps(fixed, ensure_ascii=False).encode("utf-8"))
            if encoded_bytes > MOD_MAX_RENDERED_BYTES:
                raise ModBudgetExceededError("New mod fixators exceed the encoded content budget")
        replacement = message.model_copy(update={
            "context_extensions": [*message.context_extensions, *blocks], "mod_keywords_processed": True,
        })
        replacements.append(ModMessageReplacement(index=index, original=message, replacement=replacement))
    return replacements, candidate
