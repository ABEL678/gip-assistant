"""gip-mcp-gateway — контролируемый MCP-шлюз агентов (шаг 4.3).

Периметр (ARCHITECTURE.md §7.6, RULES.md §12.5):
- три Tool, фиксированный набор, только через HTTP API backend;
- нет БД, нет драйверов БД, нет сторонних MCP-серверов;
- аутентификация агента — `GATEWAY_AGENT_TOKEN`, к backend — `GATEWAY_SERVICE_TOKEN`.
"""

__all__ = ["__version__"]

__version__ = "0.1.0"
