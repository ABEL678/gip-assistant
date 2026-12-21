"""Тесты QwenAdapter (6.14b)."""

import json
from uuid import uuid4

import httpx
import pytest

from backend.src.adapters.llm.qwen import QwenAdapter
from backend.src.domain.ports.llm_provider import LLMResult


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_defaults_applied():
    client = _client(lambda _: httpx.Response(200, json={}))
    adapter = QwenAdapter(client=client)
    try:
        assert adapter._base_url == "http://localhost:8000/v1"
        assert adapter._model_name == "Qwen/Qwen2.5-7B-Instruct"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_no_api_key_by_default():
    headers: list[httpx.Headers] = []

    def handler(request: httpx.Request) -> httpx.Response:
        headers.append(request.headers)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    client = _client(handler)
    adapter = QwenAdapter(client=client)
    try:
        await adapter.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert "authorization" not in headers[0]


@pytest.mark.asyncio
async def test_success_response_parsed():
    client = _client(
        lambda _: httpx.Response(
            200,
            json={"choices": [{"message": {"content": "qwen-ok"}}]},
        )
    )
    adapter = QwenAdapter(client=client)
    try:
        result = await adapter.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert isinstance(result, LLMResult)
    assert result.content == "qwen-ok"
    assert result.input_tokens is None
    assert result.output_tokens is None
    assert result.total_tokens is None


@pytest.mark.asyncio
async def test_usage_parsed_inherited_from_openai_compatible():
    client = _client(
        lambda _: httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "qwen-ok"}}],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 30,
                    "total_tokens": 150,
                },
            },
        )
    )
    adapter = QwenAdapter(client=client)
    try:
        result = await adapter.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert isinstance(result, LLMResult)
    assert result.content == "qwen-ok"
    assert (result.input_tokens, result.output_tokens, result.total_tokens) == (
        120,
        30,
        150,
    )


@pytest.mark.asyncio
async def test_custom_base_url_wins():
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}}]},
        )

    client = _client(handler)
    adapter = QwenAdapter(base_url="https://custom.test/v1/", client=client)
    try:
        await adapter.generate("hello", project_id=uuid4())
    finally:
        await client.aclose()

    assert adapter._base_url == "https://custom.test/v1"
    assert bodies[0]["model"] == "Qwen/Qwen2.5-7B-Instruct"
