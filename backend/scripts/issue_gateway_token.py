"""Выпуск сервисного токена gateway→backend (шаг 4.3).

Служебный CLI, в приложение не импортируется. Секрет читается только из
переменной окружения `GATEWAY_TOKEN_SECRET` (не из аргументов, не из `.env`
через settings), значение токена печатается в stdout — в логи не попадает.

Запуск (из корня репозитория):

    set GATEWAY_TOKEN_SECRET=<секрет>
    .venv\\Scripts\\python.exe backend/scripts/issue_gateway_token.py ^
        --scopes rfi:read,rfi:write,agentlog:read,agentlog:write ^
        --projects <uuid-проекта>[,<uuid-проекта>...]

Секрет должен совпадать с `GATEWAY_TOKEN_SECRET` backend и gateway;
выпущенный токен кладётся в `.env` как `GATEWAY_SERVICE_TOKEN`.

`--projects` обязателен (R2, долг 4.3(а)): клейм `projects` — проекты-периметр
сервисного токена. Токен без клейма проектных прав не имеет (403 на любой
проектный роут `/api/agent-gateway/*`), поэтому старые токены нужно
перевыпустить с `--projects` и заменить `GATEWAY_SERVICE_TOKEN`.
"""

import argparse
import os
import sys
from pathlib import Path
from uuid import UUID

# Прямой запуск `python backend/scripts/issue_gateway_token.py`: корень репо
# должен быть в sys.path, иначе `backend.src.*` не импортируется.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.src.adapters.security.gateway_token import (  # noqa: E402
    InvalidGatewayTokenError,
    issue_gateway_token,
)

DEFAULT_SCOPES = "rfi:read,rfi:write,agentlog:read,agentlog:write"
_SECRET_ENV = "GATEWAY_TOKEN_SECRET"


def _parse_scopes(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _parse_projects(raw: str) -> list[UUID]:
    projects: list[UUID] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        projects.append(UUID(value))
    return projects


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Выпустить сервисный токен gateway→backend (JWT HS256).",
    )
    parser.add_argument(
        "--scopes",
        default=DEFAULT_SCOPES,
        help=f"Список scope через запятую (по умолчанию: {DEFAULT_SCOPES})",
    )
    parser.add_argument(
        "--ttl-days",
        type=int,
        default=90,
        help="Срок жизни токена в днях (по умолчанию: 90)",
    )
    parser.add_argument(
        "--subject",
        default="gip-mcp-gateway",
        help="Клейм sub (по умолчанию: gip-mcp-gateway)",
    )
    parser.add_argument(
        "--projects",
        required=True,
        help=(
            "Обязательный клейм projects: UUID проектов-периметра через "
            "запятую (минимум один)"
        ),
    )
    args = parser.parse_args(argv)

    scopes = _parse_scopes(args.scopes)
    if not scopes:
        print("Ошибка: пустой список scope", file=sys.stderr)
        return 2
    try:
        projects = _parse_projects(args.projects)
    except ValueError:
        print(
            "Ошибка: --projects ожидает UUID проектов через запятую",
            file=sys.stderr,
        )
        return 2
    if not projects:
        print("Ошибка: пустой список проектов (--projects)", file=sys.stderr)
        return 2

    secret = os.environ.get(_SECRET_ENV, "")
    if not secret:
        print(
            f"Ошибка: переменная окружения {_SECRET_ENV} не задана",
            file=sys.stderr,
        )
        return 2

    try:
        token = issue_gateway_token(
            secret=secret,
            scopes=scopes,
            ttl_days=args.ttl_days,
            subject=args.subject,
            projects=projects,
        )
    except InvalidGatewayTokenError as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 2

    print(token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
