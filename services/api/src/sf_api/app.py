"""The HTTP API, and the Console's files next to it.

It can start agents and approve code, so every call needs the key. Without that, any website
open in the same browser could call it.
"""

import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from sf_core_sdk.interfaces import Conflict, NotFound
from starlette.middleware.trustedhost import TrustedHostMiddleware

from sf_api.models import (
    Answer,
    Factory,
    Info,
    NewWorkItem,
    WorkItemDetail,
    WorkItemSummary,
)

HEADERS = {
    # Agents write much of what the page shows. Nothing they write may run or load anything.
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def create_app(factory: Factory, key: str, hosts: list[str], web: Path | None = None) -> FastAPI:
    app = FastAPI(title="Software Factory", docs_url=None, redoc_url=None, openapi_url=None)
    # Stops a website that points its own name at this computer (DNS rebinding).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)
    app.middleware("http")(_add_headers)
    app.add_exception_handler(NotFound, _problem(404))
    app.add_exception_handler(Conflict, _problem(409))
    app.include_router(_routes(factory), prefix="/api", dependencies=[Depends(_needs(key))])
    if web is not None:
        app.mount("/", StaticFiles(directory=web, html=True))
    return app


def _routes(factory: Factory) -> APIRouter:
    """FastAPI runs these in threads, so a slow one doesn't hold up the others."""
    routes = APIRouter()

    @routes.get("/info")
    def info() -> Info:
        return factory.info()

    @routes.get("/work-items")
    def list_work_items() -> list[WorkItemSummary]:
        return factory.list_work_items()

    @routes.post("/work-items", status_code=201)
    def start(new: NewWorkItem) -> WorkItemSummary:
        return factory.start(new.request)

    @routes.get("/work-items/{work_item_id}")
    def get_work_item(work_item_id: str) -> WorkItemDetail:
        return factory.get_work_item(work_item_id)

    @routes.post("/work-items/{work_item_id}/answer", status_code=204)
    def answer(work_item_id: str, given: Answer) -> None:
        factory.answer(work_item_id, given)

    @routes.post("/work-items/{work_item_id}/start-again")
    def start_again(work_item_id: str) -> WorkItemSummary:
        return factory.start_again(work_item_id)

    _ = (info, list_work_items, start, get_work_item, answer, start_again)  # used by FastAPI
    return routes


def _needs(key: str) -> Callable[..., None]:
    bearer = HTTPBearer(auto_error=False)

    def check(given: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> None:
        if given is None or not secrets.compare_digest(given.credentials.encode(), key.encode()):
            raise HTTPException(401, "Open the Console with the link from the terminal")

    return check


async def _add_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers.update(HEADERS)
    return response


def _problem(status: int) -> Callable[[Request, Exception], Response]:
    def respond(_: Request, error: Exception) -> Response:
        return JSONResponse({"detail": str(error)}, status_code=status)

    return respond
