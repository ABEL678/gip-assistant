"""Тесты SpineClient и SpineCallService (шаг 5.2, тесты 1–8)."""

from __future__ import annotations

from uuid import uuid4

import httpx
import pytest

from backend.src.adapters.db.repositories.spine_call_log_repo import (
    SqlAlchemySpineCallLogRepository,
)
from backend.src.adapters.spine.client import SpineClient
from backend.src.domain.ports.spine_port import (
    SpineAuthError,
    SpineNotFoundError,
    SpineRequest,
    SpineScopeError,
    SpineUnavailableError,
)
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)


def _request(
    contract: SpineContract = SpineContract.K1,
    *,
    external_ids: list[str] | None = None,
) -> SpineRequest:
    return SpineRequest(
        contract=contract,
        path="/projects/P/backlog/sync/",
        payload={"items": []},
        payload_version="k1-backlog-v1",
        call_key=f"call:{uuid4().hex}",
        external_ids=(
            ["GIP-BI-1"] if external_ids is None else external_ids
        ),
        request_id=uuid4().hex,
    )


def _client(
    handler,
    *,
    token: str = "secret-token",
    scopes: set[str] | None = None,
    enabled: bool = True,
    max_attempts: int = 3,
    sleeps: list[float] | None = None,
    jitter: float = 0.0,
    rng=None,
) -> SpineClient:
    async def _sleep(delay: float) -> None:
        if sleeps is not None:
            sleeps.append(delay)

    return SpineClient(
        base_url="https://sod.test",
        api_token=token,
        scopes=scopes,
        enabled=enabled,
        max_attempts=max_attempts,
        backoff_base_seconds=0.5,
        backoff_jitter=jitter,
        rng=rng,
        sleep=_sleep,
        transport=httpx.MockTransport(handler),
    )


@pytest.fixture
def log_repo(spine_session):
    return SqlAlchemySpineCallLogRepository(spine_session)


@pytest.mark.asyncio(loop_scope="function")
async def test_send_ok_bearer_and_log(spine_session, log_repo):
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization", "")
        seen["idem"] = request.headers.get("idempotency-key", "")
        return httpx.Response(200, json={"ok": True})

    client = _client(handler, scopes={"backlog:sync"})
    service = SpineCallService(port=client, log_repo=log_repo)
    # Свой уникальный external_id: чужие строки журнала не попадают в выборку.
    ext_id = f"GIP-BI-1-{uuid4().hex[:8]}"
    request = _request(external_ids=[ext_id])
    response = await service.execute(request)

    assert response.final_status == SpineCallStatus.OK
    assert seen["auth"] == "Bearer secret-token"
    assert seen["idem"] == request.call_key
    entries = await log_repo.list_recent(10, external_id=ext_id)
    assert len(entries) == 1
    assert entries[0].status == SpineCallStatus.OK
    assert entries[0].external_ids == [ext_id]
    assert entries[0].direction == SpineDirection.TO_SOD


@pytest.mark.asyncio(loop_scope="function")
async def test_scope_missing_skips_network(spine_session, log_repo):
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        called["n"] += 1
        return httpx.Response(200, json={})

    client = _client(handler, scopes={"projects:read"})
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises((SpineAuthError, SpineScopeError, SpineUnavailableError)) as exc:
        await service.execute(_request())
    assert "scope" in str(exc.value)
    assert called["n"] == 0
    entries = await log_repo.list_recent(10)
    assert entries[0].status == SpineCallStatus.SKIPPED


@pytest.mark.asyncio(loop_scope="function")
async def test_401_403_not_retried(spine_session, log_repo):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, text="unauthorized")

    client = _client(handler, scopes={"backlog:sync"})
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises((SpineAuthError, SpineScopeError, SpineUnavailableError)) as exc:
        await service.execute(_request())
    assert "401" in str(exc.value) or "unauthorized" in str(exc.value)
    assert calls["n"] == 1

    calls["n"] = 0

    def handler403(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(403, text="forbidden")

    client = _client(handler403, scopes={"backlog:sync"})
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises((SpineAuthError, SpineScopeError, SpineUnavailableError)) as exc:
        await service.execute(_request())
    assert "403" in str(exc.value) or "forbidden" in str(exc.value)
    assert calls["n"] == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_retry_exponential_then_ok(spine_session, log_repo):
    sleeps: list[float] = []
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json={"ok": True})

    client = _client(handler, scopes={"backlog:sync"}, sleeps=sleeps)
    service = SpineCallService(port=client, log_repo=log_repo)
    ext_id = f"GIP-BI-1-{uuid4().hex[:8]}"
    response = await service.execute(_request(external_ids=[ext_id]))

    assert response.final_status == SpineCallStatus.OK
    assert calls["n"] == 3
    assert sleeps == [0.5, 1.0]
    entries = await log_repo.list_recent(10, external_id=ext_id)
    assert len(entries) == 3
    assert len({e.request_id for e in entries}) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_retry_limit_raises_unavailable(spine_session, log_repo):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, text="boom")

    client = _client(handler, scopes={"backlog:sync"}, max_attempts=3)
    service = SpineCallService(port=client, log_repo=log_repo)
    ext_id = f"GIP-BI-1-{uuid4().hex[:8]}"
    with pytest.raises((SpineAuthError, SpineScopeError, SpineUnavailableError)) as exc:
        await service.execute(_request(external_ids=[ext_id]))
    assert "500" in str(exc.value)
    assert calls["n"] == 3
    entries = await log_repo.list_recent(10, external_id=ext_id)
    assert len(entries) == 3
    assert all(e.status == SpineCallStatus.FAILED for e in entries)


@pytest.mark.asyncio(loop_scope="function")
async def test_timeout_is_timeout_status(spine_session, log_repo):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = _client(handler, scopes={"backlog:sync"}, max_attempts=1)
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises((SpineAuthError, SpineScopeError, SpineUnavailableError)):
        await service.execute(_request())
    entries = await log_repo.list_recent(10)
    assert entries[0].status == SpineCallStatus.TIMEOUT


@pytest.mark.asyncio(loop_scope="function")
async def test_disabled_makes_skipped(spine_session, log_repo):
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        called["n"] += 1
        return httpx.Response(200, json={})

    client = _client(handler, enabled=False)
    service = SpineCallService(port=client, log_repo=log_repo)
    response = await service.execute(_request())
    assert response.final_status == SpineCallStatus.SKIPPED
    assert called["n"] == 0
    entries = await log_repo.list_recent(10)
    assert entries[0].status == SpineCallStatus.SKIPPED


@pytest.mark.asyncio(loop_scope="function")
async def test_error_masks_token(spine_session, log_repo):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad token secret-token")

    client = _client(handler, scopes={"backlog:sync"})
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises((SpineAuthError, SpineScopeError, SpineUnavailableError)):
        await service.execute(_request())
    entries = await log_repo.list_recent(10)
    assert "secret-token" not in (entries[0].error or "")
    assert "***" in (entries[0].error or "")


@pytest.mark.asyncio(loop_scope="function")
async def test_backoff_jitter_within_bounds(spine_session, log_repo):
    """Jitter: задержка в диапазоне base·2^n ±20%, не точное значение."""
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    client = _client(
        handler,
        scopes={"backlog:sync"},
        max_attempts=3,
        sleeps=sleeps,
        jitter=0.2,
        rng=lambda: 0.0,  # нижняя граница: -20%
    )
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises(SpineUnavailableError):
        await service.execute(_request())
    assert len(sleeps) == 2
    assert 0.4 <= sleeps[0] <= 0.6
    assert 0.8 <= sleeps[1] <= 1.2

    sleeps.clear()
    client = _client(
        handler,
        scopes={"backlog:sync"},
        max_attempts=3,
        sleeps=sleeps,
        jitter=0.2,
        rng=lambda: 1.0,  # верхняя граница: +20%
    )
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises(SpineUnavailableError):
        await service.execute(_request())
    assert 0.4 <= sleeps[0] <= 0.6
    assert 0.8 <= sleeps[1] <= 1.2


@pytest.mark.asyncio(loop_scope="function")
async def test_jitter_never_exceeds_backoff_max(spine_session, log_repo):
    """Jitter не выводит задержку выше BACKOFF_MAX (план 5.3 §6.1)."""
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    def _client_with(rng) -> SpineClient:
        return SpineClient(
            base_url="https://sod.test",
            api_token="secret-token",
            scopes={"backlog:sync"},
            max_attempts=2,
            backoff_base_seconds=8.0,
            backoff_max_seconds=8.0,  # база равна потолку
            backoff_jitter=0.2,
            rng=rng,
            sleep=_sleep,
            transport=httpx.MockTransport(handler),
        )

    async def _sleep(delay: float) -> None:
        sleeps.append(delay)

    service = SpineCallService(port=_client_with(lambda: 1.0), log_repo=log_repo)
    with pytest.raises(SpineUnavailableError):
        await service.execute(_request())
    assert sleeps == [8.0]  # 8.0 * 1.2 = 9.6 → ограничено потолком
    assert all(delay <= 8.0 for delay in sleeps)

    sleeps.clear()
    service = SpineCallService(port=_client_with(lambda: 0.0), log_repo=log_repo)
    with pytest.raises(SpineUnavailableError):
        await service.execute(_request())
    assert sleeps == [pytest.approx(6.4)]  # 0.8 · cap


# ----------------------------------------------------------------------
# Живой прогон 12.12.2026: 404 — отдельный класс, текст ошибки осмысленный
# ----------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_404_raises_not_found(spine_session, log_repo):
    """404 — `SpineNotFoundError`, а не общий «СОД недоступен» (§2.3)."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            404, json={"status": "error", "code": "not_found", "error": "нет"}
        )

    client = _client(handler, scopes={"backlog:sync"})
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises(SpineNotFoundError) as exc:
        await service.execute(_request())
    assert "404" in str(exc.value)
    assert not isinstance(exc.value, SpineUnavailableError), (
        "404 не должен выдаваться за недоступность транспорта"
    )
    assert calls["n"] == 1, "404 не ретраится"
    entries = await log_repo.list_recent(10)
    assert entries[0].http_status == 404


@pytest.mark.asyncio(loop_scope="function")
async def test_error_text_not_empty_when_body_is_empty(spine_session, log_repo):
    """Пустое тело 503 не даёт `HTTP 503: ` — код, URL и причина на месте."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    client = _client(handler, scopes={"backlog:sync"}, max_attempts=1)
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises(SpineUnavailableError) as exc:
        await service.execute(_request())
    text = str(exc.value)
    assert "503" in text
    assert "sod.test" in text, "URL вызова нужен для диагностики"
    assert "Service Unavailable" in text, "причина из протокола обязана остаться"
    assert not text.rstrip().endswith(":"), "причина не должна быть пустой"


@pytest.mark.asyncio(loop_scope="function")
async def test_error_text_uses_envelope_error_field(spine_session, log_repo):
    """Причина берётся из конверта ошибок §2.2 (`error`), а не из HTML."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            json={
                "status": "error",
                "code": "unavailable",
                "error": "СОД на обслуживании",
            },
        )

    client = _client(handler, scopes={"backlog:sync"}, max_attempts=1)
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises(SpineUnavailableError) as exc:
        await service.execute(_request())
    assert "СОД на обслуживании" in str(exc.value)
    entries = await log_repo.list_recent(10)
    assert "СОД на обслуживании" in (entries[0].error or "")


@pytest.mark.asyncio(loop_scope="function")
async def test_error_text_masks_token_in_body(spine_session, log_repo):
    """Токен из тела ошибки маскируется и в новом тексте (§6.2)."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503, json={"error": "bad gateway for secret-token"}
        )

    client = _client(handler, scopes={"backlog:sync"}, max_attempts=1)
    service = SpineCallService(port=client, log_repo=log_repo)
    with pytest.raises(SpineUnavailableError) as exc:
        await service.execute(_request())
    assert "secret-token" not in str(exc.value)
    assert "***" in str(exc.value)
