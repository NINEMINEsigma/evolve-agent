"""List registered LLM Profile names without exporting their configuration."""

from mcp.types import ToolAnnotations

from entity.constant import INTERAGENT_LIST_LLM_PROFILES_TOOL
from entity.puretype import ListLLMProfilesRequest, ListLLMProfilesResult
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool
from interface.llm_profile_store import ILLMProfileStore
from gateway.session_queries import list_llm_profiles


class ListLLMProfiles(InteragentTool[ListLLMProfilesRequest, ListLLMProfilesResult]):
    name = INTERAGENT_LIST_LLM_PROFILES_TOOL
    description = (
        "List all registered LLM Profile names in ascending order for CreateSession selection. "
        "Includes incomplete configurations, does not probe connectivity and returns no credentials."
    )
    input_model = ListLLMProfilesRequest
    output_model = ListLLMProfilesResult
    annotations = ToolAnnotations(
        readOnlyHint=True, idempotentHint=True, destructiveHint=False, openWorldHint=False,
    )

    async def handle(self, context: InteragentToolContext, request: ListLLMProfilesRequest) -> ListLLMProfilesResult:
        return list_llm_profiles(context.gateway.get_system(ILLMProfileStore))


tool = ListLLMProfiles()
