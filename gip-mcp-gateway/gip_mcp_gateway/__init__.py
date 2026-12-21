"""gip-mcp-gateway — контролируемый MCP-шлюз агентов (G-B03/G-B04).

Периметр (ARCHITECTURE.md §7.6, RULES.md §12.5):
- три Tool, фиксированный набор, только через HTTP API backend;
- нет БД, нет драйверов БД, нет сторонних MCP-серверов;
- агент — подписанный проектно-привязанный JWT (проверка на gateway и backend);
- gateway→backend — service JWT (`GATEWAY_SERVICE_TOKEN`) + проброс `X-Agent-Token`.
"""

__all__ = ["__version__"]

__version__ = "0.2.0"
