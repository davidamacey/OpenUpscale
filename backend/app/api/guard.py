"""Who may use the API: everybody, whoever is signed in, or only what comes through the gate.

It stands in front of every route, so a new one is covered without being listed.
"""

from __future__ import annotations

import hmac
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.services.errors import Unavailable
from app.services.signin import Household

COOKIE = "openupscale_session"
GATE_HEADER = "x-gate-secret"
HEALTH = "/api/health"
SESSION = "/api/session"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def from_this_site(request: HTTPConnection) -> bool:
    """Browsers name the page that sent a request; tools do not, and hold no cookie of ours."""
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


class Guard:
    def __init__(self, app: ASGIApp, *, household: Household | None, gate: str | None) -> None:
        self._app, self._household, self._gate = app, household, gate

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (self._household is None and self._gate is None):
            await self._app(scope, receive, send)
            return
        refusal = await self._refusal(HTTPConnection(scope), scope["method"])
        await (refusal or self._app)(scope, receive, send)

    async def _refusal(self, request: HTTPConnection, method: str) -> JSONResponse | None:
        path = request.scope["path"]
        if path == HEALTH:
            return None
        if self._gate is not None:
            sent = request.headers.get(GATE_HEADER, "")
            if not hmac.compare_digest(sent.encode("latin-1"), self._gate.encode()):
                return _answer(403, "open this page through the home gate")
        if method not in SAFE_METHODS and not from_this_site(request):
            return _answer(403, "the request came from another site")
        if self._household is None or path == SESSION:
            return None
        try:
            known = await run_in_threadpool(
                self._household.signed_in, request.cookies.get(COOKIE, "")
            )
        except Unavailable as error:
            return _answer(503, str(error))
        return None if known else _answer(401, "please sign in")


def _answer(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status, headers={"Cache-Control": "no-store"})
