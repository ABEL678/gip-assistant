"""F1 (T16, R1): проводка DI — Container передаёт боевой recorder в runtime.

Цель гвардии — исключить «забыли передать recorder → прод пишет no-op»:
`Container` обязан собрать `SqlAlchemyLLMCallLogRecorder` и передать его
`RuntimeLLMAdapter`.
"""

from backend.src.adapters.api.dependencies import get_llm_call_log_recorder
from backend.src.adapters.db.repositories import (
    SqlAlchemyLLMCallLogRecorder,
)
from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.bootstrap import Container, get_container
from backend.src.config import Settings


def test_container_wires_llm_call_log_recorder():
    container = Container(Settings())

    recorder = container.llm_call_log_recorder
    assert isinstance(recorder, SqlAlchemyLLMCallLogRecorder)
    assert isinstance(container.llm_provider, RuntimeLLMAdapter)
    assert container.llm_provider._recorder is recorder


def test_dependency_returns_container_recorder():
    assert get_llm_call_log_recorder() is get_container().llm_call_log_recorder
