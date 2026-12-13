"""Narzędzia asystenta. Każdy moduł odpowiada za jedną usługę."""

from dataclasses import dataclass, field


@dataclass
class ToolResult:
    speech: str
    sources: list[dict] = field(default_factory=list)
    uncertain: bool = False
    ok: bool = True
    actions: list[dict] = field(default_factory=list)
