"""Discover and serve public MCP tools under Gateway ownership."""

import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from types import MappingProxyType
from typing import Any

from jsonschema import Draft202012Validator
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.types import Receive, Scope, Send

from abstract.discovery import StrictDiscovery
from entity.constant import GatewayErrorCode, INTERAGENT_MCP_SERVER_NAME, InteragentErrorCode
from entity.error import (
    ApplicationStoppingError, DynamicEndpointConflictError, DynamicEndpointInputError,
    DynamicEndpointNotFoundError, LifecycleFailure, SessionAccessError, SessionOperationError,
)
from gateway.interagent import tools as tool_package
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import BaseInteragentTool
from interface.gateway_system import IGatewaySystem


class InteragentMCPService:
    def __init__(self, gateway: IGatewaySystem) -> None:
        self._gateway = gateway
        discovered = StrictDiscovery().collect_vars_from_discover_package(
            tool_package, typen=BaseInteragentTool,
        )
        if not discovered:
            raise LifecycleFailure("Interagent MCP tool discovery found no declarations")
        catalog: dict[str, BaseInteragentTool] = {}
        descriptions: list[types.Tool] = []
        for tool in discovered:
            if not isinstance(tool.name, str) or re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", tool.name) is None:
                raise LifecycleFailure("Interagent MCP tool has an invalid name")
            if tool.name in catalog:
                raise LifecycleFailure(f"Duplicate interagent MCP tool: {tool.name}")
            if not isinstance(tool.description, str) or not tool.description.strip():
                raise LifecycleFailure(f"Interagent MCP tool requires a description: {tool.name}")
            for model in (tool.input_model, tool.output_model):
                if not isinstance(model, type) or not issubclass(model, BaseModel):
                    raise LifecycleFailure(f"Interagent MCP tool requires Pydantic models: {tool.name}")
            if tool.input_model.model_config.get("extra") != "forbid":
                raise LifecycleFailure(f"Interagent MCP tool must reject unknown arguments: {tool.name}")
            input_schema = tool.input_model.model_json_schema()
            output_schema = tool.output_model.model_json_schema(mode="serialization")
            if input_schema.get("type") != "object" or output_schema.get("type") != "object":
                raise LifecycleFailure(f"Interagent MCP tool schemas must describe objects: {tool.name}")
            Draft202012Validator.check_schema(input_schema)
            Draft202012Validator.check_schema(output_schema)
            if not isinstance(tool.annotations, types.ToolAnnotations):
                raise LifecycleFailure(f"Interagent MCP tool requires ToolAnnotations: {tool.name}")
            descriptions.append(types.Tool(
                name=tool.name, description=tool.description,
                inputSchema=input_schema, outputSchema=output_schema,
                annotations=tool.annotations.model_copy(deep=True),
            ))
            catalog[tool.name] = tool
        self._catalog = MappingProxyType(catalog)
        self._descriptions = tuple(sorted(descriptions, key=lambda item: item.name))

        self._server = Server(INTERAGENT_MCP_SERVER_NAME)
        self._server.list_tools()(self._list_tools)
        self._server.call_tool(validate_input=False)(self._call_tool)
        self._manager = StreamableHTTPSessionManager(
            app=self._server, stateless=True, json_response=True,
            security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """Pair SDK task-group entry and exit in the Gateway lifespan task."""
        try:
            async with self._manager.run():
                yield
        except Exception as error:
            self._gateway.runtime.record_failure(error)
            raise

    async def handle_http(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._manager.handle_request(scope, receive, send)

    async def _copy_tool_descriptions(self) -> list[types.Tool]:
        return [item.model_copy(deep=True) for item in self._descriptions]

    async def _list_tools(self) -> list[types.Tool]:
        try:
            return await self._gateway.task_owner.run_request(
                self._copy_tool_descriptions, name="interagent-mcp-list-tools",
                admission=self._gateway.admission.admit_business,
            )
        except ApplicationStoppingError:
            raise
        except Exception as error:
            self._gateway.runtime.record_failure(error)
            raise LifecycleFailure("Interagent MCP tool discovery result is unavailable") from error

    @staticmethod
    def _error(
        code: str, message: str, *, session_id: str | None = None,
        sources: list[str] | None = None, profile_name: str | None = None,
    ) -> types.CallToolResult:
        payload: dict[str, Any] = {"code": code, "message": message}
        if session_id is not None:
            payload["session_id"] = session_id
        if sources is not None:
            payload["sources"] = sources
        if profile_name is not None:
            payload["profile_name"] = profile_name
        return types.CallToolResult(
            isError=True, content=[types.TextContent(
                type="text", text=json.dumps(payload, ensure_ascii=False, allow_nan=False),
            )],
        )

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> types.CallToolResult:
        tool = self._catalog.get(name)
        if tool is None:
            # Unknown names use the SDK's ordinary tool error handling.
            raise ValueError("Unknown interagent MCP tool")
        try:
            request = self._server.request_context.request
            if not isinstance(request, Request):
                raise LifecycleFailure("Interagent MCP tool invocation requires an HTTP request")
            context = InteragentToolContext(request=request, gateway=self._gateway)
            result = await self._gateway.task_owner.run_request(
                partial(tool.call, context, arguments), name=f"interagent-mcp-{tool.name}",
                admission=self._gateway.admission.admit_business,
            )
            payload = result.model_dump(mode="json")
            return types.CallToolResult(
                isError=False, structuredContent=payload,
                content=[types.TextContent(
                    type="text", text=json.dumps(payload, ensure_ascii=False, allow_nan=False),
                )],
            )
        except ValidationError as error:
            details = "; ".join(
                f"{'.'.join(str(part) for part in item['loc']) or 'arguments'}: {item['type']}"
                for item in error.errors(include_input=False, include_context=False, include_url=False)
            )
            return self._error(InteragentErrorCode.INVALID_ARGUMENT, details)
        except SessionAccessError as error:
            return self._error(error.code, str(error), session_id=error.session_id)
        except SessionOperationError as error:
            return self._error(
                error.code, str(error), session_id=error.session_id,
                sources=error.sources, profile_name=error.profile_name,
            )
        except DynamicEndpointInputError as error:
            return self._error(InteragentErrorCode.INVALID_ARGUMENT, str(error))
        except DynamicEndpointConflictError as error:
            return self._error(InteragentErrorCode.ENDPOINT_CONFLICT, str(error))
        except DynamicEndpointNotFoundError as error:
            return self._error(GatewayErrorCode.DYNAMIC_ENDPOINT_NOT_FOUND, str(error))
        except ApplicationStoppingError:
            return self._error(GatewayErrorCode.APPLICATION_STOPPING, "Application is shutting down")
        except Exception as error:
            self._gateway.runtime.record_failure(error)
            return self._error(InteragentErrorCode.INTERNAL_ERROR, "Interagent MCP tool failed")
