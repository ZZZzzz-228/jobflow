"""Authorization code flow for the two supported OpenID Connect providers."""

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import HTTPException, Request, Response
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import constant_time_equals, decrypt_secret, encrypt_secret
from app.db.models import User, UserSettings
from app.schemas.auth import OidcIn

Provider = Literal["google", "telegram"]
FLOW_TTL = 600
COOKIE = "jobflow_oidc"
COOKIE_PATH = "/api/auth/oidc"
GOOGLE_ISSUER = "https://accounts.google.com"
TELEGRAM_ISSUER = "https://oauth.telegram.org"


@dataclass(frozen=True)
class ProviderConfig:
    client_id: str
    secret: str
    issuer: str
    authorize: str
    token: str
    jwks: str
    scope: str
    redirect: str


def config(provider: Provider) -> ProviderConfig | None:
    cfg = get_settings()
    origin = cfg.login_origin.rstrip("/")
    try:
        url = urlsplit(origin)
        if url.port == 0:
            return None
    except ValueError:
        return None
    if not url.hostname or url.path or url.query or url.fragment or url.username is not None:
        return None
    if cfg.is_production and not cfg.app_encryption_key:
        return None
    if url.scheme != "https" and not (
        url.scheme == "http" and not cfg.is_production and url.hostname in {"localhost", "127.0.0.1"}
    ):
        return None
    redirect = f"{origin}/login/{provider}"
    if provider == "google" and cfg.google_client_id and cfg.google_client_secret:
        return ProviderConfig(
            cfg.google_client_id, cfg.google_client_secret, GOOGLE_ISSUER,
            "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
            "https://www.googleapis.com/oauth2/v3/certs", "openid email profile", redirect,
        )
    if provider == "telegram" and cfg.telegram_login_client_id and cfg.telegram_login_client_secret:
        issuer = TELEGRAM_ISSUER
        return ProviderConfig(
            cfg.telegram_login_client_id, cfg.telegram_login_client_secret, issuer,
            issuer + "/auth", issuer + "/token", issuer + "/.well-known/jwks.json", "openid profile", redirect,
        )
    return None


def start(provider: Provider, response: Response) -> dict[str, str]:
    cfg = config(provider)
    if not cfg:
        raise HTTPException(503, "Этот способ входа пока недоступен.")
    state, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    flow = json.dumps(dict(provider=provider, state=state, verifier=verifier, nonce=nonce, exp=time.time()+FLOW_TTL))
    response.set_cookie(
        COOKIE, encrypt_secret(flow), max_age=FLOW_TTL, httponly=True, samesite="lax",
        secure=cfg.redirect.startswith("https:"), path=COOKIE_PATH,
    )
    response.headers["Cache-Control"] = "no-store"
    params = urlencode(dict(
        client_id=cfg.client_id, redirect_uri=cfg.redirect, response_type="code", scope=cfg.scope,
        state=state, nonce=nonce, code_challenge=challenge, code_challenge_method="S256",
    ))
    return {"url": f"{cfg.authorize}?{params}"}


async def exchange(cfg: ProviderConfig, code: str, verifier: str, nonce: str) -> dict:
    data = {
        "client_id": cfg.client_id, "grant_type": "authorization_code",
        "code": code, "code_verifier": verifier, "redirect_uri": cfg.redirect,
    }
    auth = None
    if cfg.issuer == TELEGRAM_ISSUER:
        auth = httpx.BasicAuth(cfg.client_id, cfg.secret)
    else:
        data["client_secret"] = cfg.secret
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            tokens = await client.post(cfg.token, data=data, auth=auth)
            tokens.raise_for_status()
            token = tokens.json()["id_token"]
            keys = await client.get(cfg.jwks)
            keys.raise_for_status()
        kid = jwt.get_unverified_header(token)["kid"]
        key = next(k for k in jwt.PyJWKSet.from_dict(keys.json()).keys if k.key_id == kid)
        claims = jwt.decode(
            token, key=key, algorithms=["RS256", "ES256"] if cfg.issuer == TELEGRAM_ISSUER else ["RS256"],
            audience=cfg.client_id,
            issuer=[GOOGLE_ISSUER, "accounts.google.com"] if cfg.issuer == GOOGLE_ISSUER else cfg.issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss", "nonce"]},
        )
        if not constant_time_equals(claims["nonce"], nonce) or claims.get("azp", cfg.client_id) != cfg.client_id:
            raise ValueError("Invalid identity binding")
        if not 1 <= len(claims["sub"]) <= 255:
            raise ValueError("Invalid subject")
        return claims
    except (jwt.PyJWTError, httpx.HTTPError, KeyError, ValueError, TypeError, StopIteration, AttributeError) as exc:
        raise HTTPException(400, "Сервис не подтвердил вход. Попробуйте ещё раз.") from exc


async def finish(
    session: AsyncSession, provider: Provider, payload: OidcIn, request: Request, response: Response,
) -> User:
    cfg = config(provider)
    if not cfg:
        raise HTTPException(503, "Этот способ входа пока недоступен.")
    try:
        flow = json.loads(decrypt_secret(request.cookies.get(COOKIE, "")))
        if flow["provider"] != provider or flow["exp"] <= time.time() or not constant_time_equals(
            flow["state"], payload.state
        ):
            raise ValueError("Invalid login flow")
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, "Сеанс входа истёк. Начните заново.") from exc
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    claims = await exchange(cfg, payload.code, flow["verifier"], flow["nonce"])
    email = None
    if provider == "google":
        if claims.get("email_verified") is not True:
            raise HTTPException(403, "Подтвердите адрес почты в Google.")
        try:
            email = TypeAdapter(EmailStr).validate_python(claims.get("email")).lower()
        except ValueError as exc:
            raise HTTPException(400, "Google не передал адрес почты.") from exc
    user = await session.scalar(select(User).where(User.provider == provider, User.provider_subject == claims["sub"]))
    if user:
        return user
    # Only the issuer + subject identify a returning user. Never attach a
    # Google login to an existing account just because the emails coincide.
    if email and await session.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "Этот адрес уже зарегистрирован. Используйте прежний способ входа.")
    name = claims.get("name") or claims.get("preferred_username") or (email or "Telegram").split("@")[0]
    user = User(
        provider=provider, provider_subject=claims["sub"], email=email, username=str(name).strip()[:80] or "JobFlow",
        role="user", approval_status="approved", is_active=True, settings=UserSettings(),
    )
    session.add(user)
    return user
