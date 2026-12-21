"""Тесты админки LLM (6.14c-d, M5).

httpx.AsyncClient + ASGITransport + отдельный FastAPI app + dependency_overrides
(правило AGENTS.md: TestClient не используется).
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api.dependencies import (
    get_db_session,
    get_llm_provider,
    get_llm_settings_repo,
    get_secret_cipher,
)
from backend.src.adapters.api.routes.admin_llm import router as admin_llm_router
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.user import User
from backend.src.domain.ports.llm_provider import LLMProviderPort
from backend.src.domain.ports.repositories import LLMSettingsRepository
from backend.src.domain.ports.secret_cipher import SecretCipherPort
from backend.src.domain.value_objects.enums import LLMProvider, UserRole


class FakeLLMSettingsRepository(LLMSettingsRepository):
    """In-memory настройки LLM (без БД)."""

    def __init__(self) -> None:
        self.rows: dict[UUID, LLMSettings] = {}

    async def get_by_id(self, settings_id: UUID) -> LLMSettings | None:
        return self.rows.get(settings_id)

    async def get_active(self) -> LLMSettings | None:
        for row in self.rows.values():
            if row.is_active:
                return row
        return None

    async def list_all(self) -> list[LLMSettings]:
        return list(self.rows.values())

    async def save(self, settings: LLMSettings) -> LLMSettings:
        now = datetime.now(UTC)
        if settings.created_at is None:
            settings.created_at = now
        settings.updated_at = now
        self.rows[settings.id] = settings
        return settings

    async def delete(self, settings_id: UUID) -> None:
        self.rows.pop(settings_id, None)

    async def deactivate_all(self) -> None:
        for row in self.rows.values():
            row.is_active = False


class FakeCipher(SecretCipherPort):
    """Псевдо-Fernet: помечает ciphertext префиксом, расшифровка обратима."""

    def __init__(self) -> None:
        self.plaintexts: dict[bytes, str] = {}

    def is_configured(self) -> bool:
        return True

    def encrypt(self, plaintext: str) -> bytes:
        token = f"enc::{plaintext}".encode()
        self.plaintexts[token] = plaintext
        return token

    def decrypt(self, token: bytes) -> str:
        return self.plaintexts[token]


class FakeLLMProvider(LLMProviderPort):
    """Заглушка LLM-провайдера: health_check + счётчик invalidate."""

    def __init__(self, healthy: bool = True) -> None:
        self.healthy = healthy
        self.invalidate_calls = 0

    async def generate(self, prompt: str, system_prompt: str | None = None, *, project_id):
        return "stub"

    async def health_check(self) -> bool:
        return self.healthy

    async def invalidate(self) -> None:
        self.invalidate_calls += 1


@pytest.fixture
def settings_repo() -> FakeLLMSettingsRepository:
    return FakeLLMSettingsRepository()


@pytest.fixture
def cipher() -> FakeCipher:
    return FakeCipher()


@pytest.fixture
def llm_provider() -> FakeLLMProvider:
    return FakeLLMProvider()


@pytest.fixture
async def client(settings_repo, cipher, llm_provider):
    """Клиент админки: защита get_current_user замокана фейковым юзером."""
    from backend.src.adapters.api.dependencies import get_current_user

    app = FastAPI()
    app.include_router(admin_llm_router)

    app.dependency_overrides[get_current_user] = lambda: User(
        name="admin",
        email="admin@example.com",
        role=UserRole.ADMIN,
    )
    app.dependency_overrides[get_llm_settings_repo] = lambda: settings_repo
    app.dependency_overrides[get_secret_cipher] = lambda: cipher
    app.dependency_overrides[get_llm_provider] = lambda: llm_provider

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
async def no_auth_client():
    """Клиент без подмены get_current_user — реальный 401-периметр."""
    app = FastAPI()
    app.include_router(admin_llm_router)

    async def _empty_session():
        yield None

    # Сессия БД не нужна: 401 отдаётся до обращения к данным.
    app.dependency_overrides[get_db_session] = _empty_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


def _make_settings_row(
    *,
    provider: LLMProvider = LLMProvider.QWEN,
    model_name: str = "qwen2.5:7b",
    is_active: bool = True,
    api_key_last4: str | None = "1234",
    api_key_encrypted: bytes | None = b"enc::secret-key",
) -> LLMSettings:
    return LLMSettings(
        provider=provider,
        model_name=model_name,
        base_url="http://localhost:11434/v1",
        api_key_encrypted=api_key_encrypted,
        api_key_last4=api_key_last4,
        params={"temperature": 0.2},
        is_active=is_active,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


# ---------- status ----------


@pytest.mark.asyncio
async def test_status_with_active_provider(client, settings_repo):
    """GET /status — активный провайдер + health_check=True."""
    settings_repo.rows[uuid4()] = _make_settings_row()

    response = await client.get("/api/admin/llm/status")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "qwen"
    assert body["model_name"] == "qwen2.5:7b"
    assert body["is_active"] is True
    assert body["healthy"] is True
    assert body["updated_at"] is not None


@pytest.mark.asyncio
async def test_status_without_active_provider(client):
    """GET /status без активной настройки — provider=None, healthy отдаётся."""
    response = await client.get("/api/admin/llm/status")

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] is None
    assert body["is_active"] is False


@pytest.mark.asyncio
async def test_status_unhealthy_provider(client, settings_repo, llm_provider):
    """GET /status — health_check=False проброшен в ответ."""
    settings_repo.rows[uuid4()] = _make_settings_row()
    llm_provider.healthy = False

    response = await client.get("/api/admin/llm/status")

    assert response.status_code == 200
    assert response.json()["healthy"] is False


# ---------- switch ----------


@pytest.mark.asyncio
async def test_switch_activates_and_invalidates(client, settings_repo, llm_provider):
    """POST /switch — активирует настройку и сбрасывает кэш адаптера."""
    first = _make_settings_row(model_name="qwen-old", is_active=True)
    second = _make_settings_row(model_name="openai-new", is_active=False)
    settings_repo.rows[first.id] = first
    settings_repo.rows[second.id] = second

    response = await client.post(
        "/api/admin/llm/switch", json={"settings_id": str(second.id)}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(second.id)
    assert body["is_active"] is True
    assert settings_repo.rows[first.id].is_active is False
    assert llm_provider.invalidate_calls == 1


@pytest.mark.asyncio
async def test_switch_unknown_settings_404(client, llm_provider):
    """POST /switch с несуществующим ID — 404, invalidate не вызывается."""
    response = await client.post(
        "/api/admin/llm/switch", json={"settings_id": str(uuid4())}
    )

    assert response.status_code == 404
    assert llm_provider.invalidate_calls == 0


# ---------- providers / settings ----------


@pytest.mark.asyncio
async def test_providers_never_expose_api_key(client, settings_repo):
    """GET /providers — есть last4, нет api_key/ciphertext."""
    settings_repo.rows[uuid4()] = _make_settings_row()

    response = await client.get("/api/admin/llm/providers")

    assert response.status_code == 200
    row = response.json()[0]
    assert row["api_key_last4"] == "1234"
    assert "api_key" not in row
    assert "api_key_encrypted" not in row
    assert "enc::secret-key" not in response.text


@pytest.mark.asyncio
async def test_settings_list_and_detail(client, settings_repo):
    """GET /settings — список; GET /settings/{id} — детально; чужой ID — 404."""
    row = _make_settings_row()
    settings_repo.rows[row.id] = row

    listing = await client.get("/api/admin/llm/settings")
    detail = await client.get(f"/api/admin/llm/settings/{row.id}")
    missing = await client.get(f"/api/admin/llm/settings/{uuid4()}")

    assert listing.status_code == 200
    assert len(listing.json()) == 1
    assert detail.status_code == 200
    assert detail.json()["id"] == str(row.id)
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_create_settings_encrypts_key(client, settings_repo, cipher):
    """POST /settings — ключ шифруется, в ответе только last4."""
    response = await client.post(
        "/api/admin/llm/settings",
        json={
            "provider": "openai_compatible",
            "model_name": "gpt-4o-mini",
            "base_url": "https://api.provod.ai/v1",
            "api_key": "secret-api-key-9876",
            "params": {"temperature": 0.3},
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["provider"] == "openai_compatible"
    assert body["api_key_last4"] == "9876"
    assert "api_key" not in body
    assert "secret-api-key" not in response.text

    stored = settings_repo.rows[UUID(body["id"])]
    assert stored.api_key_encrypted is not None
    assert cipher.decrypt(stored.api_key_encrypted) == "secret-api-key-9876"
    assert stored.is_active is False


@pytest.mark.asyncio
async def test_create_settings_requires_base_url_for_openai(client):
    """POST /settings: openai_compatible без base_url — 400."""
    response = await client.post(
        "/api/admin/llm/settings",
        json={"provider": "openai_compatible", "model_name": "gpt-4o-mini"},
    )

    assert response.status_code == 400
    assert "base_url" in response.json()["detail"]


@pytest.mark.asyncio
async def test_create_settings_with_placement_is_additive(client, settings_repo):
    """G-B01: placement (local/external) сохраняется и возвращается; без него — null."""
    response = await client.post(
        "/api/admin/llm/settings",
        json={
            "provider": "openai_compatible",
            "model_name": "gpt-4o-mini",
            "base_url": "https://api.provod.ai/v1",
            "placement": "external",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["placement"] == "external"
    assert settings_repo.rows[UUID(body["id"])].placement == "external"

    default_response = await client.post(
        "/api/admin/llm/settings",
        json={
            "provider": "qwen",
            "model_name": "qwen2.5",
        },
    )
    assert default_response.status_code == 201, default_response.text
    assert default_response.json()["placement"] is None

    invalid = await client.post(
        "/api/admin/llm/settings",
        json={
            "provider": "qwen",
            "model_name": "qwen2.5",
            "placement": "cloud",
        },
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_update_settings_empty_api_key_keeps_old(client, settings_repo):
    """PUT /settings: пустой api_key — ключ не меняется."""
    row = _make_settings_row()
    settings_repo.rows[row.id] = row
    old_token = row.api_key_encrypted

    response = await client.put(
        f"/api/admin/llm/settings/{row.id}",
        json={"model_name": "qwen2.5:14b", "api_key": ""},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model_name"] == "qwen2.5:14b"
    assert settings_repo.rows[row.id].api_key_encrypted == old_token
    assert settings_repo.rows[row.id].api_key_last4 == "1234"


@pytest.mark.asyncio
async def test_update_settings_new_api_key_replaces(client, settings_repo, cipher):
    """PUT /settings: непустой api_key — ключ перешифрован, last4 обновлён."""
    row = _make_settings_row()
    settings_repo.rows[row.id] = row

    response = await client.put(
        f"/api/admin/llm/settings/{row.id}",
        json={"api_key": "another-secret-key-0001"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["api_key_last4"] == "0001"
    stored = settings_repo.rows[row.id]
    assert cipher.decrypt(stored.api_key_encrypted) == "another-secret-key-0001"


@pytest.mark.asyncio
async def test_update_settings_not_found(client):
    """PUT /settings с несуществующим ID — 404."""
    response = await client.put(
        f"/api/admin/llm/settings/{uuid4()}", json={"model_name": "x"}
    )

    assert response.status_code == 404


# ---------- периметр: без токена ----------


@pytest.mark.asyncio
async def test_all_admin_routes_require_token(no_auth_client):
    """Без Bearer-токена все роуты админки LLM — 401."""
    version_id = uuid4()
    requests = [
        ("GET", "/api/admin/llm/status", None),
        ("POST", "/api/admin/llm/switch", {"settings_id": str(version_id)}),
        ("GET", "/api/admin/llm/providers", None),
        ("GET", "/api/admin/llm/settings", None),
        ("GET", f"/api/admin/llm/settings/{version_id}", None),
        ("POST", "/api/admin/llm/settings", {"provider": "qwen", "model_name": "x"}),
        ("PUT", f"/api/admin/llm/settings/{version_id}", {"model_name": "x"}),
    ]

    for method, url, payload in requests:
        response = await no_auth_client.request(method, url, json=payload)
        assert response.status_code == 401, f"{method} {url} -> {response.status_code}"
