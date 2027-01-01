"""Параллельная сверка источников CDE-tracker: Витрокад ↔ СОД (задача 9.3).

Запуск (из корня репозитория, с настроенными VITRO_* и CDE_STREAMCAD_* в .env):
    python -m backend.scripts.compare_cde_sources [--json] [--limit 20]

Оба адаптера собираются по настройкам (как `build_cde_adapter`), снимки
забираются параллельно, сравнение — `compare_snapshots` (счётчики, уникальные
листы, замечания). Код возврата: 0 — данные совпадают; 1 — есть расхождения;
2 — источник не настроен или ошибка выборки.

Отчёт (`--json`) прикладывается к чек-листу пилота как доказательство сверки
перед переключением `CDE_SOURCE=streamcad`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

from backend.src.adapters.cde.streamcad_adapter import StreamCadAdapter
from backend.src.adapters.cde.vitrocad_adapter import (
    SourceFetchError,
    VitroSharePointAdapter,
)
from backend.src.config.settings import get_settings
from backend.src.domain.cde.source_port import SourceAdapter
from backend.src.domain.services.cde_source_compare import (
    compare_snapshots,
    report_lines,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Сверка источников CDE-tracker: Витрокад ↔ СОД"
    )
    parser.add_argument(
        "--json", action="store_true", help="Вывести результат сверки в JSON"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Сколько позиций расхождений показывать в текстовом отчёте",
    )
    return parser.parse_args(argv)


def _build_adapters(settings: Any) -> tuple[SourceAdapter, SourceAdapter]:
    """Собрать оба адаптера независимо от активного `CDE_SOURCE`."""
    errors: list[str] = []
    vitro: VitroSharePointAdapter | None = None
    if settings.vitrocad_ready:
        vitro = VitroSharePointAdapter(
            base_url=settings.VITRO_BASE_URL,
            user=settings.VITRO_USER,
            password=settings.VITRO_PASSWORD,
            verify_ssl=settings.VITRO_VERIFY_SSL,
        )
    else:
        errors.append(
            "Витрокад не настроен: задайте VITRO_BASE_URL и VITRO_USER (VITRO_PASSWORD)"
        )
    stream: StreamCadAdapter | None = None
    if settings.cde_streamcad_ready:
        stream = StreamCadAdapter(
            base_url=settings.SOD_BASE_URL,
            token=settings.cde_streamcad_token,
        )
    else:
        errors.append(
            "СОД не настроен: CDE_STREAMCAD_ENABLED=true, SOD_BASE_URL и токен "
            "SOD_AGENT_BUILDER_TOKEN"
        )
    if errors or vitro is None or stream is None:
        raise RuntimeError("; ".join(errors))
    return vitro, stream


async def _amain(args: argparse.Namespace) -> int:
    settings = get_settings()
    try:
        vitro, stream = _build_adapters(settings)
    except RuntimeError as err:
        print(f"Сверка источников невозможна: {err}", file=sys.stderr)
        return 2
    try:
        left, right = await asyncio.gather(
            vitro.fetch_snapshot(), stream.fetch_snapshot()
        )
    except SourceFetchError as err:
        print(f"Ошибка выборки источника: {err}", file=sys.stderr)
        return 2
    comparison = compare_snapshots(left, right)
    if args.json:
        print(json.dumps(comparison.as_dict(), ensure_ascii=False, indent=2))
    else:
        print("\n".join(report_lines(comparison, limit=max(1, args.limit))))
    return 0 if comparison.matched else 1


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_amain(_parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
