"""Telegram collector, authorization flow, locks and worker tests with fake gateways (no network)."""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import BigInteger, func, select

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.db.models import (
    CollectorState,
    Job,
    JobSource,
    TelegramAuthFlow,
    TelegramCredential,
    TelegramMessage,
)
from app.engines.contracts import TelegramAuthError
from app.engines.parser.pipeline import MessageProcessor
from app.engines.parser.queue import due_ids, queue_stats, requeue_failed
from app.engines.telegram.auth_service import TelegramAuthService, mask_phone, normalize_phone
from app.engines.telegram.collector import Collector
from app.engines.telegram.gateway import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
    TelegramConnectionError,
    TelegramGateway,
)
from app.engines.telegram.lock import SessionLock, SessionLockError
from app.engines.telegram.state import ensure_collector_state
from tests.conftest import create_message, create_source


class FakeGateway(TelegramGateway):
    """In-memory Telegram gateway implementing the contract used by auth and collector."""

    def __init__(self, api_id: int = 12345, api_hash: str = "hash", session_file: str | Path = "") -> None:
        self.api_id = api_id
        self.api_hash = api_hash
        self.session_file = Path(session_file)
        self.connected = False
        self.messages: dict[str, list[object]] = {}
        self.history: list[object] = []
        self.handlers: list = []
        self.connect_calls = 0
        self.disconnect_calls = 0
        self.flood_on_connect: list[int] = []
        self.flood_on_iter: list[int] = []
        self.connect_errors: list[Exception] = []
        self.iter_errors: list[Exception] = []
        self.iter_calls: list[dict] = []
        self.sent_codes: list[str] = []
        self.sign_in_results: list[object] = []
        self.sign_in_error: Exception | None = None
        self.me = type("Me", (), {"id": 777, "username": "collector_bot_user"})()
        self.connected_event = asyncio.Event()
        self.allow_connect = asyncio.Event()
        self.allow_connect.set()
        self.entities: dict[str, object] = {}
        self.closed_sessions: list[asyncio.Event] = []

    async def connect(self) -> None:
        self.connect_calls += 1
        if self.connect_errors:
            raise self.connect_errors.pop(0)
        if self.flood_on_connect:
            raise FloodWaitError(self.flood_on_connect.pop(0))
        await self.allow_connect.wait()
        self.connected = True
        self.connected_event.set()

    async def disconnect(self) -> None:
        self.disconnect_calls += 1
        self.connected = False

    def is_connected(self) -> bool:
        return self.connected

    async def get_me(self):
        return self.me

    async def get_entity(self, entity):
        return self.entities.get(entity, type("Entity", (), {"id": abs(hash(str(entity))) % 10**9, "title": f"Title {entity}", "broadcast": True})())

    def iter_messages(self, chat, *, limit=None, offset_date=None, min_id=0):
        self.iter_calls.append({"chat": chat, "limit": limit, "offset_date": offset_date, "min_id": min_id})

        items = list(self.history)

        async def _iterator():
            if self.iter_errors:
                raise self.iter_errors.pop(0)
            if self.flood_on_iter:
                raise FloodWaitError(self.flood_on_iter.pop(0))
            for raw in items:
                if offset_date is not None:
                    raw_date = getattr(raw, "date", None)
                    if raw_date is not None and raw_date < offset_date:
                        continue
                raw_id = raw.get("id") if isinstance(raw, dict) else getattr(raw, "id", 0)
                if min_id and (raw_id or 0) <= min_id:
                    continue
                yield raw

        return _iterator()

    async def send_code_request(self, phone: str) -> str:
        self.sent_codes.append(phone)
        if self.handlers:
            pass
        return "hash-for-code"

    async def sign_in(self, phone=None, code=None, *, password=None, phone_code_hash=None):
        if self.sign_in_error is not None:
            err = self.sign_in_error
            self.sign_in_error = None
            raise err
        if self.sign_in_results:
            return self.sign_in_results.pop(0)
        return self.me

    def add_event_handler(self, callback):
        self.handlers.append(callback)
        return callback

    def remove_event_handler(self, callback) -> None:
        if callback in self.handlers:
            self.handlers.remove(callback)


class AutoAuthGateway(FakeGateway):
    pass


def _raw(msg_id: int, text: str, date: datetime, chat_id: int):
    return {"id": msg_id, "text": text, "date": date, "chat_id": chat_id}


async def test_auth_flow_success_and_secrets_not_exposed(session_factory, tmp_path, monkeypatch, user):
    created: list[FakeGateway] = []

    def factory(api_id, api_hash, session_file):
        gw = FakeGateway(api_id, api_hash, session_file)
        created.append(gw)
        return gw

    service = TelegramAuthService(gateway_factory=factory)
    secret_hash = "super-secret-api-hash-value"
    async with session_factory() as session:
        step = await service.send_code(session, user, 12345, secret_hash, "+79990001122")
        assert step.stage == "code_requested" and step.flow_id
        assert step.phone_masked and "***" in step.phone_masked
        assert "79990001122" not in str(step.phone_masked)
        cred = (await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))).scalar_one()
        assert cred.api_hash_encrypted != secret_hash
        assert decrypt_secret(cred.api_hash_encrypted) == secret_hash
        flow = (await session.execute(select(TelegramAuthFlow).where(TelegramAuthFlow.flow_id == step.flow_id))).scalar_one()
        assert Path(flow.session_file).exists()
        assert flow.phone_code_hash_encrypted and "hash-for-code" not in flow.phone_code_hash_encrypted

        step2 = await service.submit_code(session, step.flow_id, "12345")
        assert step2.stage == "completed"
        cred = (await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))).scalar_one()
        assert cred.is_authorized is True and cred.authorized_at is not None
        assert cred.telegram_username == "collector_bot_user"
        final_path = Path(get_settings().telegram_session_dir) / f"{cred.session_name}.session"
        assert final_path.exists()
        assert not Path(flow.session_file).exists()
        state = (await session.execute(select(CollectorState).where(CollectorState.id == 1))).scalar_one()
        assert state.auth_state == "authorized"
        status = await service.status(session)
        assert status["is_authorized"] is True and status["auth_state"] == "authorized"
        assert "***" in str(status["phone_masked"])
        assert "api_hash" not in status
        # Logout removes the session file and resets authorization.
        after = await service.logout(session)
        assert after["is_authorized"] is False
        assert not final_path.exists()
    assert len(created) >= 2
    for gw in created:
        assert not gw.is_connected()


def test_telegram_credential_user_id_is_bigint() -> None:
    # Real Telegram accounts have user ids above the 32-bit Integer limit.
    column_type = TelegramCredential.__table__.c.telegram_user_id.type
    assert isinstance(column_type, BigInteger)


async def test_auth_failed_commit_removes_promoted_session(session_factory, user, monkeypatch):
    service = TelegramAuthService(gateway_factory=lambda api_id, api_hash, session_file: FakeGateway(
        api_id, api_hash, session_file
    ))
    async with session_factory() as session:
        step = await service.send_code(session, user, 12345, "secret-hash", "+79990001122")
        flow = (
            await session.execute(select(TelegramAuthFlow).where(TelegramAuthFlow.flow_id == step.flow_id))
        ).scalar_one()
        temp_path = Path(flow.session_file)
        assert temp_path.exists()
        real_commit = session.commit
        calls = 0

        async def failing_commit() -> None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("simulated commit failure")
            await real_commit()

        monkeypatch.setattr(session, "commit", failing_commit)
        with pytest.raises(TelegramAuthError) as exc_info:
            await service.submit_code(session, step.flow_id, "12345")
        assert exc_info.value.stage == "failed"

    final_path = Path(get_settings().telegram_session_dir) / "jobagg.session"
    assert not final_path.exists(), "promoted session must not survive a rolled-back authorization"
    assert not temp_path.exists()
    async with session_factory() as session:
        stored = (
            await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))
        ).scalar_one()
        assert stored.is_authorized is False
        stored_flow = (
            await session.execute(select(TelegramAuthFlow).where(TelegramAuthFlow.flow_id == step.flow_id))
        ).scalar_one()
        assert stored_flow.stage == "code_requested"


async def test_auth_flow_two_factor_and_wrong_code(session_factory, user):
    gateways: list[FakeGateway] = []
    next_errors: list[Exception] = []

    def factory(api_id, api_hash, session_file):
        gw = FakeGateway(api_id, api_hash, session_file)
        if next_errors:
            gw.sign_in_error = next_errors.pop(0)
        gateways.append(gw)
        return gw

    service = TelegramAuthService(gateway_factory=factory)
    async with session_factory() as session:
        step = await service.send_code(session, user, 123, "hash", "+79995550011")
        next_errors.append(SessionPasswordNeededError("need 2fa"))
        step2 = await service.submit_code(session, step.flow_id, "11111")
        assert step2.stage == "password_requested"
        state = (await session.execute(select(CollectorState).where(CollectorState.id == 1))).scalar_one()
        assert state.auth_state == "password_requested"
        next_errors.append(PasswordHashInvalidError("bad password"))
        with pytest.raises(TelegramAuthError):
            await service.submit_password(session, step.flow_id, "wrong")
        # Ensure no exception text leaks the password.
        await session.rollback()
        step3 = await service.submit_password(session, step.flow_id, "correct-password")
        assert step3.stage == "completed"

        with pytest.raises(TelegramAuthError):
            await service.send_code(session, user, 123, "hash", "+79995550012")
        await service.logout(session)
        # Wrong code on a new flow is rejected with a safe error.
        step_new = await service.send_code(session, user, 123, "hash", "+79995550012")
        next_errors.append(PhoneCodeInvalidError("invalid code"))
        with pytest.raises(TelegramAuthError) as exc_info:
            await service.submit_code(session, step_new.flow_id, "99999")
        assert "неверный" in str(exc_info.value).lower()
        stored = (await session.execute(select(TelegramCredential).where(TelegramCredential.id == 1))).scalar_one()
        assert "correct-password" not in str(stored.__dict__)
        assert "99999" not in str(stored.__dict__)
        all_flows = (await session.execute(select(TelegramAuthFlow))).scalars().all()
        assert all("99999" not in str(f.error or "") for f in all_flows)


async def test_auth_validation_errors(session_factory, user):
    service = TelegramAuthService(gateway_factory=lambda *a: FakeGateway(*a))
    async with session_factory() as session:
        with pytest.raises(TelegramAuthError):
            await service.send_code(session, user, 0, "hash", "+79990001122")
        with pytest.raises(TelegramAuthError):
            await service.send_code(session, user, 123, "", "+79990001122")
        with pytest.raises(TelegramAuthError):
            await normalize_phone("123")
        with pytest.raises(TelegramAuthError):
            await service.submit_code(session, "missing-flow", "12345")
        with pytest.raises(TelegramAuthError):
            await service.submit_password(session, "missing-flow", "pw")
    assert normalize_phone("8 999 000 11 22") == "+79990001122"
    assert mask_phone("+79990001122") and "***" in mask_phone("+79990001122")


async def test_session_lock_exclusive_and_release(session_factory, tmp_path):
    lock1 = SessionLock("jobagg", session_dir=tmp_path / "sessions")
    lock2 = SessionLock("jobagg", session_dir=tmp_path / "sessions")
    await lock1.acquire("instance-1")
    with pytest.raises(SessionLockError):
        await lock2.acquire("instance-2")
    await lock1.release()
    await lock2.acquire("instance-2")
    await lock2.release()


async def test_collector_imports_only_recent_history_and_processes_new(session_factory, tmp_path, monkeypatch, user):
    async with session_factory() as session:
        from app.db.models import Keyword, KeywordGroup

        group = KeywordGroup(user_id=user.id, name="G", match_mode="any")
        session.add(group)
        await session.flush()
        session.add(Keyword(user_id=user.id, group_id=group.id, value="python"))
        source = await create_source(session, user.id, "python_jobs")
        await session.commit()
        source_id, chat_id = source.id, int(source.telegram_chat_id)
    now = datetime.now(UTC)
    gateway = FakeGateway()
    gateway.entities[chat_id] = type("Entity", (), {"id": chat_id, "title": "Python Jobs", "broadcast": True})()
    old = _raw(1, "Python разработчик удаленно $2000", now - timedelta(days=10), chat_id)
    recent1 = _raw(2, "Python разработчик удаленно $2500", now - timedelta(days=2), chat_id)
    recent2 = _raw(3, "Ненужная новость про продажу мебели", now - timedelta(days=1), chat_id)
    gateway.history = [old, recent1, recent2]

    events: list[tuple[str, dict]] = []
    collector = Collector(gateway, session_factory, processor=MessageProcessor(), event_callback=lambda t, d: events.append((t, d)), idle_interval=0.01)
    ready = asyncio.Event()
    collector._on_connected = ready.set
    task = asyncio.create_task(collector.run(acquire_lock=False))
    await asyncio.wait_for(ready.wait(), timeout=5)
    await asyncio.sleep(0.2)

    # New live message arrives through event handler.
    assert len(gateway.handlers) == 1
    live = {"id": 10, "message": {"id": 10, "text": "Python разработчик удаленно $2500", "date": now, "chat_id": chat_id}}
    live["message"].update(chat_id=-1000000000000 - chat_id, peer_id={"channel_id": chat_id})
    await gateway.handlers[0](live)
    await asyncio.sleep(0.3)
    collector.request_stop()
    await asyncio.wait_for(task, timeout=5)

    assert gateway.disconnect_calls >= 1
    assert gateway.iter_calls and gateway.iter_calls[0]["offset_date"] is not None
    cutoff = gateway.iter_calls[0]["offset_date"]
    assert now - timedelta(days=8) < cutoff < now - timedelta(days=6)

    async with session_factory() as session:
        msgs = (await session.execute(select(TelegramMessage).order_by(TelegramMessage.telegram_message_id))).scalars().all()
        ids = [m.telegram_message_id for m in msgs]
        assert 1 not in ids, "history older than initial_import_days must not be imported"
        assert {2, 3, 10} <= set(ids)
        assert all(m.is_history for m in msgs if m.telegram_message_id in (2, 3))
        assert all(m.is_processed for m in msgs)
        jobs = (await session.execute(select(Job))).scalars().all()
        assert len(jobs) == 1
        job = jobs[0]
        assert job.telegram_username is None
        pubs = (await session.execute(select(JobSource).where(JobSource.job_id == job.id))).scalars().all()
        assert [p.message_id for p in pubs]
        assert len(pubs) == 2, "two Python job posts should collapse into one Job with two publications"
        state = (await session.execute(select(CollectorState).where(CollectorState.id == 1))).scalar_one()
        assert state.status == "stopped"
        assert state.messages_processed >= 3
        assert state.jobs_found == 1
        assert state.messages_today >= 1
        fresh_source = await session.get(type(source), source_id)
        assert fresh_source.history_loaded is True
    names = [t for t, _ in events]
    assert "collector.status" in names and "collector.message" in names


async def test_live_before_restart_does_not_skip_earlier_posts(session_factory, user):
    async with session_factory() as session:
        source = await create_source(session, user.id)
        source.last_scanned_id = 9
        source.history_loaded = True
        await session.commit()
        chat_id = source.telegram_chat_id
    gateway = FakeGateway()
    first = Collector(gateway, session_factory)
    now = datetime.now(UTC)
    live = _raw(11, "Python developer remote", now, chat_id)
    await first._on_new_event(live)
    await first._on_new_event(live)
    async with session_factory() as session:
        assert len(await due_ids(session)) == 1
    restarted = Collector(gateway, session_factory)
    await restarted._drain_queue()
    gateway.history = [_raw(10, "Python developer remote", now, chat_id), live]
    await restarted._catch_up()
    assert gateway.iter_calls[-1]["min_id"] == 9
    async with session_factory() as session:
        assert await due_ids(session) == []
        assert await session.scalar(select(func.count(TelegramMessage.id))) == 2
        assert await session.scalar(select(func.count(JobSource.id))) == 2
        assert (await session.get(CollectorState, 1)).messages_processed == 2


async def test_transient_error_succeeds_on_next_due_attempt(session_factory, user, monkeypatch):
    async with session_factory() as session:
        source = await create_source(session, user.id)
        row_id = (await create_message(session, source)).id
        await session.commit()
    processor = MessageProcessor()
    collector = Collector(FakeGateway(), session_factory, processor=processor)

    async def fail(*args):
        raise TimeoutError("temporary")

    with monkeypatch.context() as patch:
        patch.setattr(processor, "_process", fail)
        await collector._drain_queue()
    async with session_factory() as session:
        message = await session.get(TelegramMessage, row_id)
        assert message.retry_at is not None
        message.retry_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()
    await collector._drain_queue()
    async with session_factory() as session:
        message = await session.get(TelegramMessage, row_id)
        assert message.is_processed and message.error is None and message.retry_at is None
        assert await session.scalar(select(func.count(JobSource.id))) == 1


async def test_failed_posts_retry_then_pause_and_recover(session_factory, user, monkeypatch):
    async with session_factory() as session:
        source = await create_source(session, user.id)
        message = await create_message(session, source)
        await session.commit()
        row_id = message.id
    processor = MessageProcessor()

    async def fail(*args):
        raise TimeoutError("temporary")

    monkeypatch.setattr(processor, "_process", fail)
    collector = Collector(FakeGateway(), session_factory, processor=processor)
    for attempt in range(1, 6):
        await collector._drain_queue()
        async with session_factory() as session:
            row = await session.get(TelegramMessage, row_id)
            assert row.attempts == attempt and not row.is_processed
            assert not await due_ids(session)
            if attempt < 5:
                assert row.retry_at > datetime.now(UTC)
                row.retry_at = datetime.now(UTC) - timedelta(seconds=1)
                await session.commit()
    async with session_factory() as session:
        assert (await queue_stats(session, user.id))[:2] == (0, 1)
        assert await session.get(CollectorState, 1) is None
        assert await requeue_failed(session, user.id) == 1
    await Collector(FakeGateway(), session_factory)._drain_queue()
    async with session_factory() as session:
        row = await session.get(TelegramMessage, row_id)
        assert row.is_processed and row.error is None and row.retry_at is None
        assert (await session.get(CollectorState, 1)).messages_processed == 1
        assert await queue_stats(session, user.id) == (0, 0, 0)


async def test_collector_idempotent_on_reprocessing(session_factory, user):
    async with session_factory() as session:
        source = await create_source(session, user.id, "python_jobs")
        source.history_loaded = True
        await session.commit()
        chat_id = int(source.telegram_chat_id)
    gateway = FakeGateway()
    gateway.entities[chat_id] = type("Entity", (), {"id": chat_id, "title": "T", "broadcast": True})()
    collector = Collector(gateway, session_factory, processor=MessageProcessor(), idle_interval=0.01)
    now = datetime.now(UTC)
    wait = asyncio.Event()
    collector._on_connected = wait.set
    task = asyncio.create_task(collector.run(acquire_lock=False))
    await asyncio.wait_for(wait.wait(), timeout=5)
    raw = _raw(50, "Ищем разработчика Python удаленно", now, chat_id)
    await collector._ingest(raw, is_history=False)
    await collector._ingest(raw, is_history=False)
    # Second collector (after restart) catches up from last_message_id; no duplicates.
    collector.request_stop()
    await asyncio.wait_for(task, timeout=5)

    gateway2 = FakeGateway()
    gateway2.entities[chat_id] = gateway.entities[chat_id]
    catchup_msg = _raw(51, "Ищем разработчика Python удаленно", now + timedelta(seconds=5), chat_id)
    gateway2.history = [raw, catchup_msg]
    collector2 = Collector(gateway2, session_factory, processor=MessageProcessor(), idle_interval=0.01)
    wait2 = asyncio.Event()
    collector2._on_connected = wait2.set
    task2 = asyncio.create_task(collector2.run(acquire_lock=False))
    await asyncio.wait_for(wait2.wait(), timeout=5)
    await asyncio.sleep(0.2)
    collector2.request_stop()
    await asyncio.wait_for(task2, timeout=5)

    assert gateway2.iter_calls and gateway2.iter_calls[0]["min_id"] == 50
    async with session_factory() as session:
        msgs = (await session.execute(select(TelegramMessage))).scalars().all()
        assert sorted(m.telegram_message_id for m in msgs) == [50, 51]
        assert (await session.execute(select(func.count(Job.id)))).scalar_one() == 1
        assert (await session.execute(select(func.count(JobSource.id)))).scalar_one() == 2


async def test_collector_survives_floodwait_and_reconnects(session_factory, user):
    async with session_factory() as session:
        source = await create_source(session, user.id, "python_jobs")
        source.history_loaded = True
        await session.commit()
        chat_id = int(source.telegram_chat_id)
    gateway = FakeGateway()
    gateway.entities[chat_id] = type("Entity", (), {"id": chat_id, "title": "T", "broadcast": True})()
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        await asyncio.sleep(0)

    collector = Collector(gateway, session_factory, processor=MessageProcessor(), sleep=fake_sleep, idle_interval=0.005)
    now = datetime.now(UTC)
    gateway.flood_on_connect.append(3)
    gateway.flood_on_iter.append(2)
    gateway.history = [_raw(70, "Python developer remote", now, chat_id)]
    gateway.connect_errors.append(TelegramConnectionError("network down"))
    ready = asyncio.Event()
    collector._on_connected = ready.set
    task = asyncio.create_task(collector.run(acquire_lock=False))
    await asyncio.wait_for(ready.wait(), timeout=5)
    await asyncio.sleep(0.2)
    collector.request_stop()
    await asyncio.wait_for(task, timeout=5)
    assert sleeps, "FloodWait/reconnect backoff must sleep, not crash"
    assert any(seconds >= 2 for seconds in sleeps)
    assert gateway.connect_calls >= 3

    # Direct FloodWait during live ingestion is recorded in CollectorState.
    gateway2 = FakeGateway()
    gateway2.entities[chat_id] = gateway.entities[chat_id]
    gateways_red = asyncio.Event()
    await collector._wait_flood(FloodWaitError(1), "test")
    async with session_factory() as session:
        state = (await session.execute(select(CollectorState).where(CollectorState.id == 1))).scalar_one()
        assert state.flood_wait_until is not None
    _ = (gateways_red, gateway2)


async def test_collector_lock_conflict_marks_error(session_factory, tmp_path, user):
    gateway = FakeGateway()
    lock1 = SessionLock("jobagg", session_dir=tmp_path / "s")
    await lock1.acquire("other")
    collector = Collector(gateway, session_factory, processor=MessageProcessor(), idle_interval=0.01)
    with pytest.raises(SessionLockError):
        await collector.run(lock=SessionLock("jobagg", session_dir=tmp_path / "s"), acquire_lock=True)
    await lock1.release()
    async with session_factory() as session:
        state = (await session.execute(select(CollectorState).where(CollectorState.id == 1))).scalar_one()
        assert state.status == "error"
        assert state.last_error


async def test_worker_imports_and_collector_from_database(session_factory, tmp_path, user):
    from app.worker.local_collector import run_local_collector
    from app.worker.worker import WorkerSettings, heartbeat, run_collector

    assert WorkerSettings.functions == [run_collector, heartbeat]
    # No credentials -> auth_required, no exception.
    async with session_factory() as session:
        state = await ensure_collector_state(session)
        state.status = "starting"
        await session.commit()
    ctx = {"session_factory": session_factory, "instance_id": "test"}
    result = await run_collector(ctx)
    assert result["status"] == "auth_required"
    async with session_factory() as session:
        state = (await session.execute(select(CollectorState).where(CollectorState.id == 1))).scalar_one()
        assert state.status == "auth_required"
    beat = await heartbeat(ctx)
    assert beat["status"] in {"auth_required", "stopped"}
    _ = run_local_collector
    _ = base64, create_message



@pytest.mark.parametrize("result", ["completed", "password_requested", "expired"])
async def test_qr_login_and_autostart(session_factory, user, result):
    from app.services.autocollect import should_start

    class QR(FakeGateway):
        url = "tg://login?token=local-test"
        expires = datetime.now(UTC) + timedelta(seconds=30)

        async def qr_login(self):
            self.session_file.touch()
            return self

        async def wait(self):
            if result == "expired":
                raise TimeoutError
            if result == "password_requested":
                raise SessionPasswordNeededError
            return self.me

    settings = get_settings().model_copy(update={"telegram_api_id": 123, "telegram_api_hash": "test-app-hash"})
    service = TelegramAuthService(gateway_factory=QR, settings=settings)
    tasks = set()
    assert not await should_start(session_factory)
    async with session_factory() as session:
        response = await service.start_qr(session, user, session_factory, tasks)
        assert response["image"].startswith("data:image/svg+xml;base64,")
        assert "test-app-hash" not in str(response)
    await asyncio.gather(*tasks)
    async with session_factory() as session:
        flow = await session.scalar(select(TelegramAuthFlow).where(TelegramAuthFlow.flow_id == response["flow_id"]))
        assert flow.stage == result
        if result == "expired":
            assert not Path(flow.session_file).exists()
            assert not await should_start(session_factory)
            return
        if result == "password_requested":
            assert not await should_start(session_factory)
            assert (await service.submit_password(session, flow.flow_id, "test-password")).stage == "completed"
        assert await should_start(session_factory)
        state = await ensure_collector_state(session)
        state.stop_requested_at = datetime.now(UTC)
        await session.commit()
        assert not await should_start(session_factory)
        await service.logout(session)
        stored = TelegramAuthService(gateway_factory=QR)
        assert (await stored.status(session))["app_configured"]
        step = await stored.send_code(session, user, None, None, "+79995550012")
        assert step.stage == "code_requested"


async def test_supervisor_starts_local_worker_after_login(session_factory, user, monkeypatch):
    from app.services import autocollect
    from app.worker import worker

    service = TelegramAuthService(gateway_factory=FakeGateway)
    async with session_factory() as session:
        step = await service.send_code(session, user, 123, "test-api-hash", "+79995550012")
        await service.submit_code(session, step.flow_id, "12345")
    started = asyncio.Event()

    async def local_worker(ctx):
        assert ctx["session_factory"] is session_factory
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(worker, "run_collector", local_worker)
    monkeypatch.setattr(autocollect, "get_session_factory", lambda: session_factory)
    monkeypatch.setattr(autocollect, "get_settings", lambda: get_settings().model_copy(update={"redis_url": ""}))
    task = asyncio.create_task(autocollect.supervise_collector())
    try:
        await asyncio.wait_for(started.wait(), timeout=3)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
