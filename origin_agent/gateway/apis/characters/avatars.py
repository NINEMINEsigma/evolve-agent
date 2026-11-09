"""Current character avatar mapping."""

import asyncio
from fastapi import APIRouter, Response
from entity.puretype import CharacterAvatarsResponse
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager
from gateway.api_support.sessions import require_session_loop
from interface.sandbox import ISandbox
from system.character_avatars import collect_character_avatars


class CharacterAvatarsAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/characters/avatars", self.handler, methods=["GET"], name="get_character_avatars", response_model=CharacterAvatarsResponse)

    async def handler(self, session_id: str, response: Response) -> CharacterAvatarsResponse:
        """Collect main and child Agent avatars without creating a Loop."""
        response.headers["Cache-Control"] = "no-store"
        loop = require_session_loop(self.get_system(ISessionManager), session_id)
        identity = loop.main_agent_identity
        return await asyncio.to_thread(
            collect_character_avatars, self.get_system(ISandbox), identity, session_id=session_id,
        )


api = CharacterAvatarsAPI()
