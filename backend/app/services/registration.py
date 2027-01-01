"""Short-lived email registration challenges and TLS-only SMTP delivery."""

import asyncio
import hmac
import secrets
import smtplib
import ssl
from datetime import timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from pathlib import Path
from string import Template

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.time import utcnow
from app.db.models import User, UserSettings
from app.db.models.user import EmailRegistration as Signup
from app.schemas.auth import RegisterIn, RegisterOut, VerifyEmailIn

LIFETIME = 600
COOLDOWN = 60
MAX_ATTEMPTS = 5


def mail_enabled() -> bool:
    cfg = get_settings()
    return bool(cfg.smtp_host and cfg.smtp_from and bool(cfg.smtp_username) == bool(cfg.smtp_password))


def registration_message(sender: str, email: str, code: str) -> EmailMessage:
    """Build a self-contained email with a selectable code even when images are blocked."""
    minutes = LIFETIME // 60
    message = EmailMessage()
    message["Subject"] = "Подтвердите регистрацию в JobFlow"
    address = Address(display_name="JobFlow", addr_spec=parseaddr(sender)[1])
    message["From"] = address
    message["To"] = email
    message.set_content(
        f"Ваш код для регистрации в JobFlow — {code}.\n\n"
        f"Код действует {minutes} минут. Никому его не сообщайте.\n\n"
        "Если вы не регистрировались в JobFlow, просто удалите это письмо."
    )
    banner_id = make_msgid(domain=address.domain)
    template = Template(Path(__file__).with_name("registration_email.html").read_text(encoding="utf-8"))
    html = template.substitute(code=code, minutes=minutes, banner_id=banner_id[1:-1])
    message.add_alternative(html, subtype="html")
    message.get_body(preferencelist=("html",)).add_related(
        Path(__file__).with_name("registration_banner.jpg").read_bytes(),
        maintype="image", subtype="jpeg", cid=banner_id, disposition="inline",
    )
    return message


def send_code(email: str, code: str) -> None:
    cfg = get_settings()
    message = registration_message(cfg.smtp_from, email, code)
    context = ssl.create_default_context()
    if cfg.smtp_security == "ssl":
        transport = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=12, context=context)
    else:
        transport = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=12)
    with transport as smtp:
        if cfg.smtp_security == "starttls":
            smtp.starttls(context=context)
        if cfg.smtp_username:
            smtp.login(cfg.smtp_username, cfg.smtp_password)
        smtp.send_message(message)


def _digest(challenge_id: str, code: str) -> str:
    return hmac.digest(
        get_settings().jwt_secret.encode(), f"jobflow:signup:{challenge_id}:{code}".encode(), "sha256"
    ).hex()


def _can_replace(user: User) -> bool:
    return (user.approval_status == "pending" and user.role == "user" and user.provider is None
            and user.deleted_at is None and user.is_active)


async def request_code(
    session: AsyncSession, *, registration: RegisterIn | None = None, previous: str | None = None,
) -> RegisterOut:
    if not mail_enabled():
        raise HTTPException(503, "Регистрация по почте пока недоступна. Попробуйте позже.")
    now = utcnow()
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge_id = secrets.token_urlsafe(32)
    values = dict(challenge_id=challenge_id, code_digest=_digest(challenge_id, code),
                  sent_at=now, expires_at=now + timedelta(seconds=LIFETIME), attempts=0)
    cooldown = Signup.sent_at <= now - timedelta(seconds=COOLDOWN)
    if registration:
        email = registration.email.lower()
        existing = await session.scalar(select(User).where(User.email == email))
        if existing and not _can_replace(existing):
            raise HTTPException(409, "Пользователь с таким email уже существует. Войдите в свой аккаунт.")
        values.update(
            username=(registration.username or "").strip() or email.split("@")[0][:80],
            password_hash=await asyncio.to_thread(hash_password, registration.password),
        )
        insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else pg_insert
        statement = (
            insert(Signup).values(email=email, **values)
            .on_conflict_do_update(index_elements=["email"], set_=values, where=cooldown)
        )
    else:
        statement = update(Signup).where(
            Signup.challenge_id == previous, Signup.expires_at > now, cooldown
        ).values(**values)
    recipient = await session.scalar(statement.returning(Signup.email))
    if recipient is None:
        if previous and not await session.scalar(select(Signup.email).where(
            Signup.challenge_id == previous, Signup.expires_at > now
        )):
            raise HTTPException(410, "Срок действия кода истёк. Начните регистрацию заново.")
        raise HTTPException(429, "Новый код можно запросить через минуту.")
    await session.execute(delete(Signup).where(Signup.expires_at <= now))
    await session.commit()
    try:
        await asyncio.to_thread(send_code, recipient, code)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        await session.execute(delete(Signup).where(Signup.challenge_id == challenge_id))
        await session.commit()
        raise HTTPException(503, "Не удалось отправить письмо. Повторите регистрацию позже.") from exc
    return RegisterOut(challenge_id=challenge_id, expires_in=LIFETIME, resend_after=COOLDOWN)


async def confirm_code(session: AsyncSession, payload: VerifyEmailIn) -> User:
    # Claim an attempt atomically, including on SQLite. A successful claim and
    # the account creation are committed together by the caller.
    signup = await session.scalar(
        update(Signup).where(
            Signup.challenge_id == payload.challenge_id, Signup.expires_at > utcnow(),
            Signup.attempts < MAX_ATTEMPTS,
        ).values(attempts=Signup.attempts + 1).returning(Signup)
    )
    if signup is None:
        raise HTTPException(400, "Код истёк или исчерпаны попытки. Запросите новый код.")
    if not hmac.compare_digest(signup.code_digest, _digest(signup.challenge_id, payload.code)):
        await session.commit()
        raise HTTPException(400, "Неверный код. Проверьте последнее письмо.")
    user = await session.scalar(select(User).where(User.email == signup.email).with_for_update())
    if user and not _can_replace(user):
        raise HTTPException(409, "Аккаунт уже существует. Войдите в него.")
    if user is None:
        user = User(email=signup.email, role="user", is_active=True, settings=UserSettings())
        session.add(user)
    user.password_hash = signup.password_hash
    user.username = signup.username
    user.approval_status = "approved"
    await session.delete(signup)
    return user
