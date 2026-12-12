"""D1 (живой прогон К3): документированный запуск скрипта бутстрапа.

Докстринг `backend/scripts/bootstrap_admin.py` предлагает запуск
`python -m backend.scripts.bootstrap_admin --email … --role GIP`. Пока в
модуле не было guard'а `if __name__ == "__main__"`, `-m` исполнял только тело
модуля: argparse не вызывался, роль не менялась, код возврата — 0, то есть
оператор считал шаг выполненным, а права не выдавались.

Тест стережёт именно точку входа: он запускает **дочерний процесс** той же
командой из докстринга на живой БД (данные тестовые, как в
`test_bootstrap_admin_end_to_end.py`: строка создаётся с уникальным uuid и
удаляется в teardown) и проверяет и вывод, и факт в БД. Без guard'а роль
осталась бы `OBSERVER` — тест падает.
"""

import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select

from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.value_objects.enums import UserRole

#: Корень репозитория: дочерний процесс запускается оттуда же, откуда
#: оператор запускает документированную команду (`.env` читается из cwd).
REPO_ROOT = Path(__file__).resolve().parents[2]


async def _role_of(user_id: UUID) -> str | None:
    async with AsyncSessionLocal() as session:
        return (
            await session.execute(
                select(UserModel.role).where(UserModel.id == user_id)
            )
        ).scalar_one_or_none()


@pytest.mark.asyncio(loop_scope="function")
async def test_module_entry_point_promotes_role():
    """`python -m backend.scripts.bootstrap_admin --role GIP` меняет роль."""
    email = f"d1-guard-{uuid4().hex[:12]}@example.com"
    async with AsyncSessionLocal() as session:
        user = UserModel(
            name="Кандидат D1 guard", email=email, role=UserRole.OBSERVER.value
        )
        session.add(user)
        await session.flush()
        user_id = user.id
        await session.commit()

    assert await _role_of(user_id) == UserRole.OBSERVER.value
    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "backend.scripts.bootstrap_admin",
                "--email",
                email,
                "--role",
                "GIP",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )

        assert completed.returncode == 0, completed.stderr
        # Скрипт обязан **сказать**, что сделал: молчаливый exit 0 —
        # ровно тот симптом, из-за которого дефект попал в прогон.
        assert "role=GIP" in completed.stdout, completed.stdout
        assert await _role_of(user_id) == UserRole.GIP.value
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(UserModel).where(UserModel.id == user_id)
            )
            await session.commit()
