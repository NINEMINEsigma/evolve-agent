"""Validate and project dynamic endpoint inputs before queue admission."""

import json
from ipaddress import IPv6Address, ip_address

from fastapi import Request

from entity.constant import DYNAMIC_ENDPOINT_SOURCE, SYSTEM_CHARACTER_NAME
from entity.puretype import DynamicEndpointInput, DynamicEndpointRequest
from entry.agent_support.multimodal import validate_content_blocks
from gateway.http_boundary import raise_request_validation


def prepare_dynamic_input(
    payload: DynamicEndpointRequest, request: Request, endpoint_name: str,
) -> DynamicEndpointInput:
    raw_content = payload.content
    raw_blocks = None
    has_content = False
    if isinstance(raw_content, list):
        raw_blocks = [block.model_dump(mode="json") for block in raw_content]
        error = validate_content_blocks(raw_blocks)
        if error is not None:
            raise_request_validation(error, location=("body", "content"))
        has_content = any(
            block.type != "text" or bool(block.text.strip()) for block in raw_content
        )
    elif isinstance(raw_content, str):
        has_content = bool(raw_content.strip())
    if not has_content and not payload.message.strip():
        raise_request_validation(
            "Either 'content' or 'message' must contain non-blank text or valid media",
            location=("body",),
        )

    sender_name = payload.sender_character_name
    sender_session_id = payload.sender_session_id
    sender_port = payload.sender_port
    if sender_name is not None and sender_port is None:
        raise_request_validation(
            "A sender service port is required with a sender character name",
            location=("body", "sender_port"),
        )
    peer = request.client
    if sender_port is not None and peer is None:
        raise_request_validation(
            "A direct peer address is required with a sender service port",
            location=("body", "sender_port"),
        )
    character_name = SYSTEM_CHARACTER_NAME
    prefix = f"[{DYNAMIC_ENDPOINT_SOURCE}] {endpoint_name}\n"
    if sender_name is not None or sender_session_id is not None or sender_port is not None:
        sender_ip = peer.host if peer is not None else None
        if sender_name is not None and sender_ip is not None:
            try:
                address = ip_address(sender_ip)
            except ValueError:
                raise_request_validation(
                    "The direct peer address must be an IP address",
                    location=("body", "sender_character_name"),
                )
            host = f"[{sender_ip}]" if isinstance(address, IPv6Address) else sender_ip
            character_name = f"{sender_name}@{host}:{sender_port}"
        source = json.dumps({
            "sender_character_name": sender_name,
            "sender_session_id": sender_session_id,
            "sender_ip": sender_ip,
            "sender_port": sender_port,
        }, ensure_ascii=False)
        prefix += f"Source: {source}\n"

    if not has_content:
        return DynamicEndpointInput(
            character_name=character_name, content=prefix + payload.message, used="message",
        )
    if raw_blocks is not None:
        return DynamicEndpointInput(
            character_name=character_name,
            content=[{"type": "text", "text": prefix}, *raw_blocks],
            used="content",
        )
    if not isinstance(raw_content, str):
        raise TypeError("Nonempty dynamic endpoint text must be a string")
    return DynamicEndpointInput(
        character_name=character_name, content=prefix + raw_content, used="content",
    )
