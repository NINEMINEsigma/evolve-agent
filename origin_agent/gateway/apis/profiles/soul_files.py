"""Expose the current selectable SOUL files."""

from fastapi import APIRouter, Response

from entity.puretype import SoulFilesResponse
from interface.api_component import APIComponent
from interface.llm_profile_store import ILLMProfileStore


class ListSoulFilesAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/llm/soul-files", self.handler, methods=["GET"],
            name="list_soul_files", response_model=SoulFilesResponse,
        )

    async def handler(self, response: Response) -> SoulFilesResponse:
        response.headers["Cache-Control"] = "no-store"
        return SoulFilesResponse(files=self.get_system(ILLMProfileStore).list_soul_files())


api = ListSoulFilesAPI()
