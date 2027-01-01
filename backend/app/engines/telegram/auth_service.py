"""Interactive Telegram login service backed by encrypted DB credentials."""

from __future__ import annotations

import asyncio
import base64
import os
import re
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import qrcode
from qrcode.image.svg import SvgPathFillImage
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret, encrypt_secret
from app.core.time import utcnow
from app.db.models import Source, TelegramAuthFlow, TelegramCredential, User
from app.engines.contracts import AuthStep, TelegramAuthError
from app.engines.telegram import client_factory
from app.engines.telegram.credentials import sanitize_session_name, session_file_for
from app.engines.telegram.gateway import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
    TelegramConnectionError,
    TelegramGateway,
    TelegramGatewayError,
)
from app.services.state import ensure_collector_state

logger = get_logger(__name__)

AUTH_FLOW_TTL = timedelta(minutes=10)
DEFAULT_SESSION_NAME = "jobagg"
GatewayFactory = Callable[[int, str, Path], TelegramGateway]


def normalize_phone(phone: str) -> str:
    """Normalize a phone number to international ``+digits`` form."""
    if not isinstance(phone, str) or not phone.strip():
        raise TelegramAuthError("Укажите номер телефона Telegram.", stage="failed")
    raw = phone.strip()
    digits = re.sub(r"\D", "", raw)
    if not 10 <= len(digits) <= 15:
        raise TelegramAuthError("Некорректный номер телефона Telegram.", stage="failed")
    if raw.startswith("+"):
        normalized = f"+{digits}"
    elif len(digits) == 11 and digits[0] in {"7", "8"}:
        normalized = f"+7{digits[1:]}"
    elif len(digits) == 10 and digits[0] == "9":
        normalized = f"+7{digits}"
    else:
        normalized = f"+{digits}"
    return normalized


def mask_phone(phone: str | None) -> str | None:
    """Mask a phone number for API responses and logs."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", str(phone))
    if len(digits) >= 8:
        return f"+{digits[:4]}***{digits[-4:-2]}-{digits[-2:]}"
    if len(digits) >= 4:
        return f"+{digits[:2]}***{digits[-2:]}"
    return "***"


def _validate_api_id(api_id: Any) -> int:
    if isinstance(api_id, bool):
        raise TelegramAuthError("api_id должен быть положительным целым числом.", stage="failed")
    try:
        value = int(api_id)
    except (TypeError, ValueError) as exc:
        raise TelegramAuthError("api_id должен быть положительным целым числом.", stage="failed") from exc
    if value <= 0:
        raise TelegramAuthError("api_id должен быть положительным целым числом.", stage="failed")
    return value


def _validate_api_hash(api_hash: Any) -> str:
    if not isinstance(api_hash, str) or not api_hash.strip():
        raise TelegramAuthError("Укажите api_hash Telegram.", stage="failed")
    return api_hash.strip()


def _error_name(exc: BaseException) -> str:
    return type(exc).__name__


def _is_password_needed(exc: BaseException) -> bool:
    return isinstance(exc, SessionPasswordNeededError) or _error_name(exc) == "SessionPasswordNeededError"


def _classify_error(exc: BaseException, default: str) -> tuple[str, str | None, bool]:
    """Return (safe message, stage, terminal) without exposing raw exception data."""
    name = _error_name(exc)
    if isinstance(exc, TelegramAuthError):
        return str(exc), getattr(exc, "stage", None), False
    if isinstance(exc, FloodWaitError) or name == "FloodWaitError":
        seconds_raw = getattr(exc, "seconds", 1)
        try:
            seconds = max(1, int(seconds_raw))
        except (TypeError, ValueError):
            seconds = 1
        return f"Слишком много попыток. Повторите через {seconds} с.", None, False
    if isinstance(exc, PhoneCodeExpiredError) or name == "PhoneCodeExpiredError":
        return "Срок действия кода истёк. Запросите новый код.", "expired", True
    if isinstance(exc, PhoneCodeInvalidError) or name == "PhoneCodeInvalidError":
        return "Неверный код подтверждения. Проверьте код и попробуйте снова.", None, False
    if isinstance(exc, PasswordHashInvalidError) or name == "PasswordHashInvalidError":
        return "Неверный пароль двухфакторной аутентификации.", None, False
    if isinstance(exc, TelegramConnectionError) or isinstance(
        exc, (ConnectionError, TimeoutError, OSError, asyncio.TimeoutError)
    ):
        return "Не удалось связаться с Telegram. Проверьте подключение и повторите попытку.", None, False
    if isinstance(exc, TelegramGatewayError):
        message = str(exc).strip()
        return message or default, None, False
    return default, None, False


def _extract_user_fields(me: Any) -> tuple[int | None, str | None]:
    if me is None:
        return None, None
    if isinstance(me, dict):
        raw_id = me.get("id")
        raw_username = me.get("username")
    else:
        raw_id = getattr(me, "id", None)
        raw_username = getattr(me, "username", None)
    user_id: int | None
    try:
        user_id = int(raw_id) if raw_id is not None else None
    except (TypeError, ValueError):
        user_id = None
    username = str(raw_username).strip().lstrip("@") if raw_username else None
    return user_id, username or None


def _unlink_quietly(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.debug("Unable to remove Telegram session file")


class TelegramAuthService:
    """Manage Telegram login flows, encrypted credentials and session files."""

    def __init__(
        self,
        gateway_factory: GatewayFactory | None = None,
        *,
        settings: Settings | None = None,
    ) -> None:
        self._gateway_factory: GatewayFactory = gateway_factory or client_factory.create_gateway
        self._settings = settings

    def _get_settings(self) -> Settings:
        return self._settings or get_settings()

    async def _get_credential(self, session: AsyncSession) -> TelegramCredential | None:
        return (
            await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))
        ).scalar_one_or_none()

    def _resolve_session_path(self, settings: Settings, raw_path: str | None) -> Path | None:
        if not raw_path:
            return None
        path = Path(raw_path)
        if not path.is_absolute():
            path = Path(settings.telegram_session_dir) / path
        try:
            base = Path(settings.telegram_session_dir).resolve()
            resolved = path.resolve()
        except OSError:
            return None
        if not resolved.is_relative_to(base):
            return None
        return resolved

    async def _close_gateway(self, gateway: TelegramGateway | None) -> None:
        if gateway is None:
            return
        try:
            await gateway.disconnect()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("Telegram gateway disconnect failed: %s", type(exc).__name__)

    async def _commit_quietly(self, session: AsyncSession) -> None:
        try:
            await session.commit()
        except Exception as exc:
            logger.warning("Unable to persist Telegram auth state: %s", type(exc).__name__)
            try:
                await session.rollback()
            except Exception:
                pass

    def app_keys(self, credential: TelegramCredential | None) -> tuple[int, str] | None:
        settings = self._get_settings()
        if settings.telegram_api_id and settings.telegram_api_hash:
            return settings.telegram_api_id, settings.telegram_api_hash
        if credential and credential.api_id and credential.api_hash_encrypted:
            try:
                return credential.api_id, decrypt_secret(credential.api_hash_encrypted)
            except ValueError:
                return None
        return None

    async def _prepare_login(self, session: AsyncSession, user: User, api_id=None, api_hash=None):
        credential = await self._get_credential(session)
        if credential and credential.is_authorized:
            raise TelegramAuthError("Сначала отключите текущий аккаунт.", stage="failed")
        if api_id is None and api_hash is None:
            keys = self.app_keys(credential)
            if not keys:
                raise TelegramAuthError("Сначала настройте приложение Telegram на сервере.", stage="failed")
            api_id, api_hash = keys
        api_id = _validate_api_id(api_id)
        api_hash = _validate_api_hash(api_hash)
        await session.execute(update(TelegramAuthFlow).where(
            TelegramAuthFlow.stage.in_(["qr_requested", "password_requested", "code_requested"])
        ).values(stage="expired", phone_code_hash_encrypted=None))
        if credential is None:
            credential = TelegramCredential(id=1, session_name=DEFAULT_SESSION_NAME)
            session.add(credential)
        credential.user_id = user.id
        credential.api_id = api_id
        credential.api_hash_encrypted = encrypt_secret(api_hash)
        return credential, api_id, api_hash

    async def start_qr(self, session: AsyncSession, user: User, factory, tasks: set) -> dict[str, str]:
        credential, api_id, api_hash = await self._prepare_login(session, user)
        credential.phone = None
        settings = self._get_settings()
        settings.ensure_directories()
        flow_id = str(uuid.uuid4())
        path = Path(settings.telegram_session_dir) / f"auth_{flow_id}.session"
        gateway = self._gateway_factory(api_id, api_hash, path)
        try:
            async with asyncio.timeout(25):
                await gateway.connect()
                qr = await gateway.qr_login()
            image = qrcode.make(qr.url, image_factory=SvgPathFillImage).to_string()
            flow = TelegramAuthFlow(user_id=user.id, flow_id=flow_id, session_file=str(path),
                                    stage="qr_requested", expires_at=qr.expires)
            session.add(flow)
            await session.commit()
        except (Exception, asyncio.CancelledError) as exc:
            await self._close_gateway(gateway)
            _unlink_quietly(path)
            if isinstance(exc, asyncio.CancelledError):
                raise
            message, _, _ = _classify_error(exc, "Не удалось получить QR-код. Проверьте подключение к Telegram.")
            raise TelegramAuthError(message, stage="failed") from None
        task = asyncio.create_task(self._wait_qr(factory, flow_id, gateway, qr, path))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return {"flow_id": flow_id, "image": "data:image/svg+xml;base64," + base64.b64encode(image).decode()}

    async def _wait_qr(self, factory, flow_id, gateway, qr, path):
        keep_file = False
        try:
            try:
                async with asyncio.timeout(65):
                    me = await qr.wait()
                stage = "completed"
            except TimeoutError:
                stage = "expired"
            except Exception as exc:
                stage = "password_requested" if _is_password_needed(exc) else "failed"
            finally:
                await self._close_gateway(gateway)
            async with factory() as session:
                flow = await session.scalar(select(TelegramAuthFlow).where(
                    TelegramAuthFlow.flow_id == flow_id).with_for_update())
                credential = await self._get_credential(session)
                if not flow or flow.stage != "qr_requested" or not credential or credential.is_authorized:
                    return
                if stage == "completed":
                    user_id, username = _extract_user_fields(me)
                    await self._complete_flow(session, flow, credential, self._get_settings(), path,
                                              user_id=user_id, username=username)
                    return
                flow.stage = stage
                if stage == "password_requested":
                    flow.expires_at = utcnow() + AUTH_FLOW_TTL
                await session.commit()
                keep_file = stage == "password_requested"
        except Exception as exc:
            logger.warning("Telegram QR login failed: %s", type(exc).__name__)
        finally:
            if not keep_file:
                _unlink_quietly(path)

    async def send_code(
        self,
        session: AsyncSession,
        user: User,
        api_id: Any,
        api_hash: Any,
        phone: Any,
    ) -> AuthStep:
        """Store encrypted credentials, request a Telegram code and create a flow."""
        settings = self._get_settings()
        normalized_phone = normalize_phone(phone)
        masked = mask_phone(normalized_phone) or "***"
        settings.ensure_directories()
        credential, api_id_value, api_hash_value = await self._prepare_login(session, user, api_id, api_hash)
        credential.phone = normalized_phone
        if not credential.session_name:
            credential.session_name = DEFAULT_SESSION_NAME

        state = await ensure_collector_state(session)
        flow_id = str(uuid.uuid4())
        temp_path = Path(settings.telegram_session_dir) / f"auth_{flow_id}.session"
        temp_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            temp_path.touch(exist_ok=True)
        except OSError as exc:
            raise TelegramAuthError(
                "Не удалось создать временный файл сессии Telegram.", stage="failed"
            ) from exc

        flow = TelegramAuthFlow(
            user_id=user.id,
            flow_id=flow_id,
            phone_masked=masked,
            session_file=str(temp_path),
            stage="code_requested",
            expires_at=utcnow() + AUTH_FLOW_TTL,
        )
        session.add(flow)

        gateway: TelegramGateway | None = None
        closed = False
        try:
            gateway = self._gateway_factory(api_id_value, api_hash_value, temp_path)
            await gateway.connect()
            raw_hash = await gateway.send_code_request(normalized_phone)
            code_hash = raw_hash if isinstance(raw_hash, str) else getattr(raw_hash, "phone_code_hash", None)
            if not code_hash:
                raise TelegramGatewayError("Telegram не вернул идентификатор кода подтверждения.")
            flow.phone_code_hash_encrypted = encrypt_secret(str(code_hash))
            flow.stage = "code_requested"
            flow.error = None
            state.auth_state = "code_requested"
            state.auth_phone = masked
            state.telegram_phone_masked = masked
            state.auth_error = None
            await session.commit()
            return AuthStep(
                flow_id=flow_id,
                stage="code_requested",
                phone_masked=masked,
                message="Код подтверждения отправлен в Telegram.",
            )
        except Exception as exc:
            await self._close_gateway(gateway)
            closed = True
            message, _, _ = _classify_error(
                exc, "Не удалось отправить код подтверждения. Повторите попытку."
            )
            flow.stage = "failed"
            flow.error = message
            state.auth_state = "unauthorized"
            state.auth_phone = masked
            state.telegram_phone_masked = masked
            state.auth_error = message
            _unlink_quietly(temp_path)
            await self._commit_quietly(session)
            logger.warning("Telegram send_code failed: %s", type(exc).__name__)
            raise TelegramAuthError(message, stage="failed") from None
        finally:
            if not closed:
                await self._close_gateway(gateway)

    async def _load_active_flow(
        self,
        session: AsyncSession,
        flow_id: str,
        *,
        expected_stage: str,
    ) -> TelegramAuthFlow:
        flow = (
            await session.execute(select(TelegramAuthFlow).where(TelegramAuthFlow.flow_id == flow_id))
        ).scalar_one_or_none()
        if flow is None:
            raise TelegramAuthError(
                "Сессия авторизации не найдена. Запросите новый код.", stage="failed"
            )
        if flow.stage == "completed":
            raise TelegramAuthError("Авторизация Telegram уже завершена.", stage="completed")
        settings = self._get_settings()
        if flow.expires_at <= utcnow():
            message = "Срок действия кода подтверждения истёк. Запросите новый код."
            flow.stage = "expired"
            flow.error = message
            flow.completed_at = None
            _unlink_quietly(self._resolve_session_path(settings, flow.session_file))
            state = await ensure_collector_state(session)
            state.auth_error = message
            await self._commit_quietly(session)
            raise TelegramAuthError(message, stage="expired")
        if flow.stage == "failed":
            message = flow.error or "Сессия авторизации неактивна. Запросите новый код."
            raise TelegramAuthError(message, stage="failed")
        if flow.stage == "expired":
            raise TelegramAuthError(
                "Срок действия кода подтверждения истёк. Запросите новый код.", stage="expired"
            )
        if flow.stage != expected_stage:
            if flow.stage == "password_requested":
                message = "Сначала введите пароль двухфакторной аутентификации Telegram."
            elif flow.stage == "code_requested":
                message = "Сначала подтвердите код из Telegram."
            else:
                message = "Сессия авторизации неактивна. Запросите новый код."
            raise TelegramAuthError(message, stage=flow.stage)
        return flow

    async def _load_gateway_context(
        self,
        session: AsyncSession,
        flow: TelegramAuthFlow,
    ) -> tuple[TelegramCredential, Path]:
        credential = await self._get_credential(session)
        if credential is None or not credential.api_id or not credential.api_hash_encrypted:
            raise TelegramAuthError(
                "Учётные данные Telegram не найдены. Запросите новый код.", stage="failed"
            )
        settings = self._get_settings()
        temp_path = self._resolve_session_path(settings, flow.session_file)
        if temp_path is None:
            raise TelegramAuthError(
                "Некорректный путь к временному файлу сессии Telegram.", stage="failed"
            )
        return credential, temp_path

    async def _record_flow_error(
        self,
        session: AsyncSession,
        flow: TelegramAuthFlow,
        message: str,
        *,
        expired: bool = False,
    ) -> None:
        flow.error = message
        if expired:
            flow.stage = "expired"
        state = await ensure_collector_state(session)
        state.auth_error = message
        if flow.phone_masked:
            state.auth_phone = flow.phone_masked
        if expired:
            state.auth_state = "unauthorized"
            settings = self._get_settings()
            _unlink_quietly(self._resolve_session_path(settings, flow.session_file))
        await self._commit_quietly(session)

    async def submit_code(self, session: AsyncSession, flow_id: str, code: Any) -> AuthStep:
        """Submit a login code; return a password step or complete authorization."""
        clean_flow_id = str(flow_id).strip() if flow_id is not None else ""
        if not clean_flow_id:
            raise TelegramAuthError("Не указан идентификатор сессии авторизации.", stage="failed")
        flow = await self._load_active_flow(session, clean_flow_id, expected_stage="code_requested")
        code_value = str(code).strip() if isinstance(code, (str, int)) and not isinstance(code, bool) else ""
        if not re.fullmatch(r"\d{5,6}", code_value):
            message = "Код должен состоять из 5–6 цифр."
            await self._record_flow_error(session, flow, message)
            raise TelegramAuthError(message, stage="code_requested")

        try:
            credential, temp_path = await self._load_gateway_context(session, flow)
            if not flow.phone_code_hash_encrypted:
                raise TelegramAuthError(
                    "Идентификатор кода подтверждения не найден. Запросите новый код.", stage="failed"
                )
            settings = self._get_settings()
            api_hash = decrypt_secret(credential.api_hash_encrypted or "")
            phone_code_hash = decrypt_secret(flow.phone_code_hash_encrypted)
        except (TelegramAuthError, ValueError) as exc:
            message = (
                str(exc)
                if isinstance(exc, TelegramAuthError)
                else "Не удалось прочитать сохранённые данные авторизации. Запросите новый код."
            )
            await self._record_flow_error(session, flow, message, expired=True)
            raise TelegramAuthError(message, stage="failed") from None

        gateway: TelegramGateway | None = None
        closed = False
        result: Any = None
        try:
            gateway = self._gateway_factory(int(credential.api_id or 0), api_hash, temp_path)
            await gateway.connect()
            result = await gateway.sign_in(
                phone=credential.phone,
                code=code_value,
                phone_code_hash=phone_code_hash,
            )
        except Exception as exc:
            await self._close_gateway(gateway)
            closed = True
            if _is_password_needed(exc):
                flow.stage = "password_requested"
                flow.error = None
                state = await ensure_collector_state(session)
                state.auth_state = "password_requested"
                state.auth_phone = flow.phone_masked
                state.auth_error = None
                try:
                    await session.commit()
                except Exception as commit_exc:
                    await self._commit_quietly(session)
                    raise TelegramAuthError(
                        "Не удалось сохранить состояние авторизации.", stage="failed"
                    ) from commit_exc
                return AuthStep(
                    flow_id=flow.flow_id,
                    stage="password_requested",
                    phone_masked=flow.phone_masked,
                    message="Введите пароль двухфакторной аутентификации Telegram.",
                )
            message, stage, expired = _classify_error(
                exc, "Не удалось подтвердить код. Попробуйте ещё раз."
            )
            await self._record_flow_error(session, flow, message, expired=expired)
            logger.warning("Telegram submit_code failed: %s", type(exc).__name__)
            raise TelegramAuthError(message, stage=stage or flow.stage) from None
        finally:
            if not closed:
                await self._close_gateway(gateway)

        me = result
        user_id, username = _extract_user_fields(me)
        if user_id is None and gateway is not None:
            try:
                me = await gateway.get_me()
                user_id, username = _extract_user_fields(me)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Telegram get_me after login failed: %s", type(exc).__name__)
        await self._close_gateway(gateway)
        closed = True
        return await self._complete_flow(
            session, flow, credential, settings, temp_path, user_id=user_id, username=username
        )

    async def submit_password(self, session: AsyncSession, flow_id: str, password: Any) -> AuthStep:
        """Complete a two-factor login using the password without storing it."""
        clean_flow_id = str(flow_id).strip() if flow_id is not None else ""
        if not clean_flow_id:
            raise TelegramAuthError("Не указан идентификатор сессии авторизации.", stage="failed")
        flow = await self._load_active_flow(session, clean_flow_id, expected_stage="password_requested")
        if not isinstance(password, str) or not password or len(password) > 256:
            message = "Введите пароль двухфакторной аутентификации Telegram."
            await self._record_flow_error(session, flow, message)
            raise TelegramAuthError(message, stage="password_requested")

        try:
            credential, temp_path = await self._load_gateway_context(session, flow)
            api_hash = decrypt_secret(credential.api_hash_encrypted or "")
        except (TelegramAuthError, ValueError) as exc:
            message = (
                str(exc)
                if isinstance(exc, TelegramAuthError)
                else "Не удалось прочитать сохранённые данные авторизации. Запросите новый код."
            )
            await self._record_flow_error(session, flow, message, expired=True)
            raise TelegramAuthError(message, stage="failed") from None

        gateway: TelegramGateway | None = None
        closed = False
        result: Any = None
        try:
            gateway = self._gateway_factory(int(credential.api_id or 0), api_hash, temp_path)
            await gateway.connect()
            result = await gateway.sign_in(password=password)
        except Exception as exc:
            await self._close_gateway(gateway)
            closed = True
            message, stage, expired = _classify_error(
                exc, "Не удалось подтвердить пароль. Попробуйте ещё раз."
            )
            await self._record_flow_error(session, flow, message, expired=expired)
            logger.warning("Telegram submit_password failed: %s", type(exc).__name__)
            raise TelegramAuthError(message, stage=stage or flow.stage) from None
        finally:
            if not closed:
                await self._close_gateway(gateway)

        me = result
        user_id, username = _extract_user_fields(me)
        if user_id is None and gateway is not None:
            try:
                me = await gateway.get_me()
                user_id, username = _extract_user_fields(me)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Telegram get_me after password failed: %s", type(exc).__name__)
        await self._close_gateway(gateway)
        closed = True
        settings = self._get_settings()
        return await self._complete_flow(
            session, flow, credential, settings, temp_path, user_id=user_id, username=username
        )

    async def _complete_flow(
        self,
        session: AsyncSession,
        flow: TelegramAuthFlow,
        credential: TelegramCredential,
        settings: Settings,
        temp_path: Path,
        *,
        user_id: int | None,
        username: str | None,
    ) -> AuthStep:
        final_path = session_file_for(credential.session_name or DEFAULT_SESSION_NAME, settings)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if temp_path.resolve() != final_path.resolve():
                if not temp_path.exists():
                    raise TelegramAuthError(
                        "Временный файл сессии Telegram не найден. Начните авторизацию заново.",
                        stage="failed",
                    )
                os.replace(temp_path, final_path)
            else:
                final_path.touch(exist_ok=True)
        except TelegramAuthError:
            raise
        except OSError as exc:
            raise TelegramAuthError(
                "Не удалось сохранить файл сессии Telegram. Повторите авторизацию.", stage="failed"
            ) from exc

        now = utcnow()
        credential.is_authorized = True
        credential.authorized_at = now
        credential.last_validated_at = now
        if user_id is not None:
            credential.telegram_user_id = user_id
        if username:
            credential.telegram_username = username

        flow.stage = "completed"
        flow.completed_at = now
        flow.error = None
        flow.phone_code_hash_encrypted = None

        state = await ensure_collector_state(session)
        if state.status == "auth_required":
            state.status = "stopped"
        state.stop_requested_at = None
        state.auth_state = "authorized"
        state.auth_phone = flow.phone_masked
        state.telegram_phone_masked = flow.phone_masked
        state.auth_error = None
        if user_id is not None:
            state.telegram_user_id = user_id
        if username:
            state.telegram_username = username
        try:
            await session.commit()
        except Exception as exc:
            logger.warning("Unable to finish Telegram authorization: %s", type(exc).__name__)
            try:
                await session.rollback()
            except Exception:
                pass
            # Without a committed credential the promoted session file would let a future
            # login attach to an unknown Telegram account; drop it together with temp state.
            _unlink_quietly(final_path)
            _unlink_quietly(temp_path)
            raise TelegramAuthError(
                "Не удалось сохранить авторизацию Telegram. Повторите попытку.", stage="failed"
            ) from exc
        return AuthStep(
            flow_id=flow.flow_id,
            stage="completed",
            phone_masked=flow.phone_masked,
            message="Авторизация Telegram выполнена.",
        )

    async def status(self, session: AsyncSession) -> dict[str, Any]:
        """Return a secret-free authorization and collector status snapshot."""
        credential = await self._get_credential(session)
        state = await ensure_collector_state(session)
        active_sources = int(
            (
                await session.execute(
                    select(func.count(Source.id)).where(
                        Source.status == "active",
                        Source.deleted_at.is_(None),
                    )
                )
            ).scalar_one()
            or 0
        )
        phone_masked = state.auth_phone
        if phone_masked is None and credential is not None and credential.phone:
            phone_masked = mask_phone(credential.phone)
        is_authorized = bool(credential is not None and credential.is_authorized)
        auth_state = state.auth_state or ("authorized" if is_authorized else "unauthorized")
        return {
            "app_configured": bool(self.app_keys(credential)),
            "auto_collect": self._get_settings().collector_enabled,
            "paused": bool(state.stop_requested_at),
            "is_authorized": is_authorized,
            "auth_state": auth_state,
            "phone_masked": phone_masked if is_authorized else None,
            "authorized_at": credential.authorized_at if credential else None,
            "telegram_username": credential.telegram_username if credential else None,
            "telegram_user_id": credential.telegram_user_id if credential else None,
            "collector_status": state.status,
            "active_sources": active_sources,
            "auth_error": state.auth_error,
        }

    async def logout(self, session: AsyncSession) -> dict[str, Any]:
        """Delete the active session file and reset authorization flags."""
        settings = self._get_settings()
        credential = await self._get_credential(session)
        state = await ensure_collector_state(session)
        if state.instance_id and state.status in {"starting", "running", "reconnecting", "stopping"}:
            state.stop_requested_at = utcnow()
            state.status = "stopping"
            await session.commit()
            for _ in range(30):
                await asyncio.sleep(0.2)
                await session.refresh(state)
                if not state.instance_id:
                    break
        if credential is not None:
            final_path = session_file_for(credential.session_name or DEFAULT_SESSION_NAME, settings)
            try:
                final_path.unlink(missing_ok=True)
            except OSError as exc:
                raise TelegramAuthError("Сбор ещё останавливается. Повторите отключение.", stage="failed") from exc
            for suffix in ("-journal", "-wal", "-shm"):
                _unlink_quietly(Path(f"{final_path}{suffix}"))
            credential.is_authorized = False
            credential.authorized_at = None
            credential.telegram_user_id = None
            credential.telegram_username = None
        state.stop_requested_at = utcnow()
        state.auth_phone = state.telegram_phone_masked = None
        if credential:
            credential.phone = None
        state.auth_state = "unauthorized"
        state.auth_error = None
        state.telegram_user_id = None
        state.telegram_username = None
        await session.commit()
        return await self.status(session)


__all__ = [
    "AUTH_FLOW_TTL",
    "TelegramAuthService",
    "mask_phone",
    "normalize_phone",
    "sanitize_session_name",
]
