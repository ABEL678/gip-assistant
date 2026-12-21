"""Совместимость: выпуск service-токена gateway→backend (G-B03).

Прежний статический JWT без jti/audience/issuer больше не принимается.
Обёртка делегирует в `manage_mcp_access.py issue-service-token`: токен
регистрируется в БД (`gateway_service_tokens`) и может быть отозван.
Для проектно-привязанных agent-токенов используйте `issue-subject`.
"""

import argparse
import sys

from manage_mcp_access import main as manage_main

DEFAULT_SCOPES = "gateway:proxy,audit:write"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Выпустить service-токен gateway→backend (JWT HS256 с jti).",
    )
    parser.add_argument("--scopes", default=DEFAULT_SCOPES)
    parser.add_argument("--ttl-days", type=int, default=30)
    parser.add_argument("--subject", default="gip-mcp-gateway")
    args = parser.parse_args(argv)
    return manage_main(
        [
            "issue-service-token",
            "--subject",
            args.subject,
            "--scopes",
            args.scopes,
            "--ttl-days",
            str(args.ttl_days),
        ]
    )


if __name__ == "__main__":
    sys.exit(main())
