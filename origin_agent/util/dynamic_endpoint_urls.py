"""Normalize endpoint names and build encoded callback addresses."""

from __future__ import annotations

import unicodedata
from urllib.parse import quote

from entity.constant import (
    DYNAMIC_ENDPOINT_CONFIGURED_URL_NOTE,
    DYNAMIC_ENDPOINT_LOCAL_URL_NOTE,
)
from entity.error import DynamicEndpointInputError
from entity.puretype import DynamicEndpointAddress, DynamicEndpointInfo


def normalize_dynamic_endpoint_name(name: str) -> str:
    normalized = name.strip().replace("/", "_").replace(" ", "-")
    if (
        not normalized
        or normalized in (".", "..")
        or any(char in '{}<>"#?\\' for char in normalized)
        or any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in name)
    ):
        raise DynamicEndpointInputError(f"Invalid dynamic endpoint name: {name!r}")
    return normalized


def build_dynamic_endpoint_path(session_id: str, agent_name: str, name: str) -> str:
    segments = (session_id, agent_name, name)
    for label, segment in zip(("session_id", "agent_name", "name"), segments):
        if (
            not segment.strip()
            or segment in (".", "..")
            or "/" in segment
            or "\\" in segment
            or any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in segment)
        ):
            raise DynamicEndpointInputError(
                f"Dynamic endpoint {label} cannot be routed as a path segment: {segment!r}"
            )
    return "/dynamic/" + "/".join(quote(segment, safe="") for segment in segments)


def build_dynamic_endpoint_address(
    info: DynamicEndpointInfo,
    *,
    gateway_host: str,
    gateway_port: int,
) -> DynamicEndpointAddress:
    path = build_dynamic_endpoint_path(info.session_id, info.agent_name, info.name)
    if (
        not gateway_host
        or any(char.isspace() or char in "/\\?#@[]:" for char in gateway_host)
        or any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in gateway_host)
        or type(gateway_port) is not int
        or not 1 <= gateway_port <= 65535
    ):
        raise DynamicEndpointInputError("Configured Gateway host or port cannot form a callback URL")
    host = "127.0.0.1" if gateway_host == "0.0.0.0" else gateway_host
    note = (
        DYNAMIC_ENDPOINT_LOCAL_URL_NOTE
        if host.lower() in ("127.0.0.1", "localhost")
        else DYNAMIC_ENDPOINT_CONFIGURED_URL_NOTE
    )
    return DynamicEndpointAddress(
        url=path,
        absolute_url=f"http://{host}:{gateway_port}{path}",
        absolute_url_note=note,
    )
