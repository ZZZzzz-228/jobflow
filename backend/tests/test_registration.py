"""Registration API with a local SMTP capture and simulated OpenID providers."""

import base64
import hashlib
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app.api.deps import auth_limiter
from app.core.config import get_settings
from app.core.time import utcnow
from app.db.models import User
from app.db.models.user import EmailRegistration
from app.db.session import get_session
from app.main import create_app
from app.services import oidc, registration
from tests.conftest import TEST_PASSWORD

SIGNUP = {"email": "test@example.com", "password": TEST_PASSWORD}


@pytest_asyncio.fixture
async def client(session_factory, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 200)
    auth_limiter.reset()
    app = create_app()

    async def db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as api:
        yield api


@pytest.fixture
def outbox(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.example.com")
    monkeypatch.setattr(get_settings(), "smtp_from", "jobflow@example.com")
    sent = []
    monkeypatch.setattr(registration, "send_code", lambda email, code: sent.append(code))
    return sent


async def test_unconfigured_services(client):
    assert (await client.get("/api/auth/providers")).json() == {"email": False, "google": False, "telegram": False}
    assert (await client.post("/api/auth/register", json=SIGNUP)).status_code == 503
    assert (await client.post("/api/auth/oidc/google/start")).status_code == 503


@pytest.mark.parametrize("security,port", [("ssl", 465), ("starttls", 587)])
async def test_registration_email_transport(client, monkeypatch, security, port):
    cfg = get_settings()
    for key, value in {
        "smtp_host": "smtp.example.com", "smtp_from": "jobflow@example.com",
        "smtp_username": "jobflow", "smtp_password": "test", "smtp_port": port, "smtp_security": security,
    }.items():
        monkeypatch.setattr(cfg, key, value)
    with patch("smtplib.SMTP_SSL" if security == "ssl" else "smtplib.SMTP") as transport:
        registration.send_code(SIGNUP["email"], "012345")
    assert transport.call_args.args == ("smtp.example.com", port)
    smtp = transport.return_value.__enter__.return_value
    if security == "starttls":
        smtp.starttls.assert_called_once()
        assert smtp.method_calls[0][0] == "starttls"
    else:
        smtp.starttls.assert_not_called()
    smtp.login.assert_called_once_with("jobflow", "test")
    raw = smtp.send_message.call_args.args[0].as_bytes(policy=policy.SMTP)
    message = BytesParser(policy=policy.default).parsebytes(raw)
    assert message["To"] == SIGNUP["email"]
    sender, = message["From"].addresses
    assert sender.display_name == "JobFlow" and sender.addr_spec == cfg.smtp_from
    plain = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    assert "012345" in plain and "10 минут" in plain
    assert ">012345</td>" in html and "10&nbsp;минут" in html
    banner, = [part for part in message.walk() if part.get_content_type() == "image/jpeg"]
    assert banner.get_content_disposition() == "inline"
    assert f'cid:{banner["Content-ID"][1:-1]}' in html
    assert banner.get_content().startswith(b"\xff\xd8")


async def test_google_does_not_link_an_existing_email(client, user, db_session, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "login_origin", "https://example.com")
    monkeypatch.setattr(cfg, "google_client_id", "123456")
    monkeypatch.setattr(cfg, "google_client_secret", "fixture")
    user.email = "owner@example.com"
    await db_session.commit()

    async def exchange(*args):
        return {"email": user.email, "email_verified": True, "sub": "123"}

    monkeypatch.setattr(oidc, "exchange", exchange)
    start = await client.post("/api/auth/oidc/google/start")
    state = parse_qs(urlsplit(start.json()["url"]).query)["state"][0]
    result = await client.post("/api/auth/oidc/google/finish", json={"state": state, "code": "sample"})
    assert result.status_code == 409
    await db_session.refresh(user)
    assert user.provider is None and user.provider_subject is None


async def test_email_retry_limit_resend_and_single_use(client, outbox, db_session):
    start = await client.post("/api/auth/register", json=SIGNUP)
    challenge = {"challenge_id": start.json()["challenge_id"]}
    code = outbox[0]
    assert len(code) == 6 and code.isdigit()
    assert not await db_session.scalar(select(User.id))
    assert (await client.post("/api/auth/register/resend", json=challenge)).status_code == 429
    wrong = "000000" if code != "000000" else "000001"
    for number in [wrong] * 5 + [code]:
        assert (await client.post("/api/auth/register/verify", json={**challenge, "code": number})).status_code == 400
    signup = await db_session.get(EmailRegistration, SIGNUP["email"])
    assert signup.attempts == 5 and signup.password_hash != SIGNUP["password"]
    signup.sent_at -= timedelta(seconds=61)
    await db_session.commit()
    again = await client.post("/api/auth/register/resend", json=challenge)
    assert again.status_code == 202 and len(outbox) == 2
    assert (await client.post("/api/auth/register/verify", json={**challenge, "code": code})).status_code == 400
    data = {"challenge_id": again.json()["challenge_id"], "code": outbox[-1]}
    result = await client.post("/api/auth/register/verify", json=data)
    assert result.status_code == 200 and result.json()["user"]["role"] == "user"
    assert (await client.post("/api/auth/register/verify", json=data)).status_code == 400
    assert (await client.post("/api/auth/login", json=SIGNUP)).status_code == 200


async def test_expired_code_and_undeliverable_mail(client, outbox, db_session, monkeypatch):
    start = await client.post("/api/auth/register", json=SIGNUP)
    signup = await db_session.get(EmailRegistration, SIGNUP["email"])
    signup.expires_at = utcnow() - timedelta(seconds=1)
    signup.sent_at -= timedelta(minutes=11)
    await db_session.commit()
    data = {"challenge_id": start.json()["challenge_id"], "code": outbox[0]}
    assert (await client.post("/api/auth/register/verify", json=data)).status_code == 400

    def fail(*args):
        raise OSError("offline")

    monkeypatch.setattr(registration, "send_code", fail)
    assert (await client.post("/api/auth/register", json=SIGNUP)).status_code == 503
    assert not await db_session.scalar(select(User.id))
    assert not await db_session.scalar(select(EmailRegistration.email))


@pytest.mark.parametrize("provider", ["telegram", "google"])
async def test_social_signup_and_return(client, db_session, monkeypatch, provider):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "login_origin", "https://example.com")
    prefix = "google" if provider == "google" else "telegram_login"
    monkeypatch.setattr(cfg, prefix + "_client_id", "123456")
    monkeypatch.setattr(cfg, prefix + "_client_secret", "fixture")
    config = oidc.config(provider)
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key(), as_dict=True)
    base = f"/api/auth/oidc/{provider}"
    claims = {}
    params = {}

    def respond(request):
        if str(request.url) == config.jwks:
            return httpx.Response(200, json={"keys": [{**jwk, "kid": "test-key", "alg": "RS256"}]})
        assert str(request.url) == config.token
        form = parse_qs(request.content.decode())
        verifier = form["code_verifier"][0]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        assert params["code_challenge"] == [challenge]
        assert form["redirect_uri"] == params["redirect_uri"]
        if provider == "telegram":
            assert request.headers["Authorization"] == "Basic " + base64.b64encode(b"123456:fixture").decode()
            assert "client_secret" not in form
        else:
            assert form["client_secret"] == ["fixture"]
        token = jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "test-key"})
        return httpx.Response(200, json={"id_token": token})

    original = httpx.AsyncClient
    monkeypatch.setattr(oidc.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(respond), **kw))

    async def begin():
        nonlocal params
        start = await client.post(base + "/start")
        url = urlsplit(start.json()["url"])
        params = parse_qs(url.query)
        assert params["redirect_uri"] == [f"https://example.com/login/{provider}"]
        assert params["code_challenge_method"] == ["S256"]
        assert params["scope"] == ["openid profile" if provider == "telegram" else "openid email profile"]
        assert "fixture" not in start.text and "HttpOnly" in start.headers["set-cookie"]
        now = int(utcnow().timestamp())
        claims.update(iss=config.issuer, aud=config.client_id, sub="123", iat=now, exp=now+600, nonce=params["nonce"][0])
        if provider == "google":
            claims.update(email="social@example.com", email_verified=True)
        return {"state": params["state"][0], "code": "sample"}

    data = await begin()
    assert (await client.post(base + "/finish", json={**data, "state": "a"*43})).status_code == 400
    claims["nonce"] = "wrong"
    assert (await client.post(base + "/finish", json=data)).status_code == 400
    data = await begin()
    claims["aud"] = "other-client"
    assert (await client.post(base + "/finish", json=data)).status_code == 400
    data = await begin()
    claims["exp"] = int(utcnow().timestamp()) - 1
    assert (await client.post(base + "/finish", json=data)).status_code == 400
    if provider == "google":
        data = await begin()
        claims["email_verified"] = False
        assert (await client.post(base + "/finish", json=data)).status_code == 403
    data = await begin()
    first = await client.post(base + "/finish", json=data)
    assert first.status_code == 200, first.text
    user = first.json()["user"]
    assert user["role"] == "user" and user["provider"] == provider
    assert user["email"] == claims.get("email")
    assert (await client.post(base + "/finish", json=data)).status_code == 400
    again = await client.post(base + "/finish", json=await begin())
    assert again.json()["user"]["id"] == user["id"]
    stored = await db_session.get(User, user["id"])
    assert stored.password_hash is None
    stored.is_active = False
    await db_session.commit()
    assert (await client.post(base + "/finish", json=await begin())).status_code == 403
