"""Household sign-in and sign-out."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Cookie, Header, Response

from app import schemas
from app.api.deps import Config, SignIn
from app.api.errors import Error
from app.api.guard import COOKIE
from app.services.errors import Conflict

router = APIRouter(prefix="/session", tags=["session"])
Token = Annotated[str, Cookie(alias=COOKIE, include_in_schema=False)]


@router.get("")
def session_state(
    settings: Config, household: SignIn, response: Response, token: Token = ""
) -> schemas.Session:
    response.headers["Cache-Control"] = "no-store"
    if settings.gate_secret_file:
        return schemas.Session(
            mode="gate", signed_in=True, sign_out_url=settings.sign_out_url or None
        )
    if household is None:
        return schemas.Session(mode="open", signed_in=True)
    return schemas.Session(mode="passphrase", signed_in=household.signed_in(token))


@router.post("", status_code=204, responses={429: {"model": Error}})
def session_start(
    body: schemas.SignInRequest,
    household: SignIn,
    response: Response,
    # Overwritten by the web server in front, which is the only way in.
    x_real_ip: Annotated[str, Header(include_in_schema=False)] = "",
    origin: Annotated[str, Header(include_in_schema=False)] = "",
) -> None:
    if household is None:
        raise Conflict("sign-in is not turned on")
    token = household.sign_in(body.passphrase.get_secret_value(), x_real_ip)
    response.set_cookie(
        COOKIE,
        token,
        max_age=household.max_age_s,
        httponly=True,
        samesite="lax",
        # A home network is often plain HTTP; the page's own address says which it is.
        secure=origin.startswith("https://"),
        path="/",
    )


@router.delete("", status_code=204)
def session_end(household: SignIn, response: Response, token: Token = "") -> None:
    if household is not None and token:
        household.sign_out(token)
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax")
