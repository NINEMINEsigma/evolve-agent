"""Global metadata Profile state."""

from fastapi import APIRouter

from entity.puretype import MetadataProfileState
from interface.api_component import APIComponent
from interface.session_metadata_service import ISessionMetadataService


class GetMetadataProfileAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/metadata/profile", self.handler, methods=["GET"],
            name="get_metadata_profile", response_model=MetadataProfileState,
        )

    async def handler(self) -> MetadataProfileState:
        """Return the authoritative global metadata Profile state."""
        return self.get_system(ISessionMetadataService).get_state()


api = GetMetadataProfileAPI()
