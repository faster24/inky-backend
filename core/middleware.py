import logging
from typing import Optional
from urllib.parse import urlsplit

from fastapi import HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from core.settings import settings

logger = logging.getLogger(__name__)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# Obsidian's own pages. The Inky Sync plugin runs there and brings its own key
OBSIDIAN_ORIGIN = "app://obsidian.md"


async def verify_token() -> dict:
    """The one person using this Inky. There is no token any more: LocalOnly keeps everyone else out."""
    from apps.auth.service import PickAccount, auth_service

    try:
        return {"uid": auth_service.current_user()["uid"]}
    except PickAccount:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Pick which account to open first. Reload Inky to see them.")


def _refusal(headers: Headers) -> Optional[str]:
    host = headers.get("host", "")
    try:
        local = urlsplit(f"//{host}").hostname in LOCAL_HOSTS
    except ValueError:
        local = False
    if not local:
        return "Inky only answers on this computer. Open it as localhost."

    origin = headers.get("origin")
    if origin is None:
        # Images, links and plain GETs from another site carry no Origin, but browsers mark them
        foreign = headers.get("sec-fetch-site") == "cross-site"
    else:
        foreign = origin not in (f"http://{host}", OBSIDIAN_ORIGIN, *settings.allowed_origins)
    return "Inky doesn't take requests from other websites." if foreign else None


class LocalOnly:
    """Stands in for sign-in. The server listens on this computer only, but every website open in its browser
    can still send requests to localhost, or point its own name at 127.0.0.1. Both are refused here."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        why = _refusal(Headers(scope=scope)) if scope["type"] == "http" else None
        if why:
            logger.warning(f"Refused {scope['method']} {scope['path']}: {why}")
            await JSONResponse({"detail": why}, status.HTTP_403_FORBIDDEN)(scope, receive, send)
        else:
            await self.app(scope, receive, send)


def setup_middleware(app):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(LocalOnly)  # added last, so it runs first
