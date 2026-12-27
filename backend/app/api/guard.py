"""Who may use the API: everybody, whoever is signed in, or only what comes through the gate.

It stands in front of every route, so a new one is covered without being listed. In every mode it refuses
changes that a page of another site asks for.
"""

from __future__ import annotations

import hmac
from collections.abc import Sequence
from ipaddress import ip_address
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.services.errors import Unavailable
from app.services.signin import Household

COOKIE = "openupscale_session"
GATE_HEADER = "x-gate-secret"
# Say only whether the app and its database answer.
PROBES = ("/api/health", "/api/ready")
SESSION = "/api/session"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
# Endings that nobody can register on the internet (RFC 6761, RFC 6762, RFC 8375 and ICANN's .internal).
HOME_NAMES = ("*.localhost", "*.local", "*.home.arpa", "*.internal")


def from_this_site(request: HTTPConnection) -> bool:
    """Whether a browser sent this from one of our own pages. Tools and other apps send neither header.

    Sec-Fetch-Site comes first, because it is right behind any proxy; browsers send it over HTTPS only.
    Another site's page cannot set these headers, nor X-Forwarded-Host without a preflight that we refuse.
    https://pkg.go.dev/net/http#CrossOriginProtection
    """
    if site := request.headers.get("sec-fetch-site"):
        return site in ("same-origin", "none")
    origin = request.headers.get("origin")
    if origin is None:
        return True
    own = (request.headers.get("host"), request.headers.get("x-forwarded-host"))
    return urlsplit(origin).netloc in filter(None, own)


def _is_address_or_short_name(host: str) -> bool:
    """192.168.1.20, [fd00::1], localhost or nas: none can be the name of a site on the internet."""
    try:
        name = urlsplit(f"//{host}").hostname or ""
    except ValueError:
        return False
    if name and "." not in name and ":" not in name:
        return True
    try:
        ip_address(name)
    except ValueError:
        return False
    return True


class Guard:
    def __init__(
        self,
        app: ASGIApp,
        *,
        household: Household | None,
        gate: str | None,
        hosts: Sequence[str] = (),
    ) -> None:
        self._app, self._household, self._gate = app, household, gate
        # Off unless the owner lists names, so that the page opens under any name. The list stops DNS
        # rebinding: a foreign site that points its own name at this machine.
        self._named = (
            TrustedHostMiddleware(app, allowed_hosts=[*HOME_NAMES, *hosts], www_redirect=False)
            if hosts
            else None
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in PROBES:
            await self._app(scope, receive, send)
            return
        request = HTTPConnection(scope)
        refusal = await self._refusal(request, scope["method"])
        await (refusal or self._behind(request))(scope, receive, send)

    def _behind(self, request: HTTPConnection) -> ASGIApp:
        if self._named and not _is_address_or_short_name(request.headers.get("host", "")):
            return self._named
        return self._app

    async def _refusal(self, request: HTTPConnection, method: str) -> JSONResponse | None:
        path = request.scope["path"]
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
