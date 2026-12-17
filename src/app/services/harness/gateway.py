"""单次调查的预算与授权。所有计数都由服务端维护。"""
from app.infrastructure import telemetry
from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import uuid4

MAX_ROUNDS = 4
MAX_TOOLS = 3


class Halt(Exception):
    """可向界面返回的固定停止原因。"""


@dataclass
class Gateway:
    authorize: Callable[[], bool]
    run_id: str = field(default_factory=lambda: uuid4().hex)
    rounds: int = 0
    tools: set[str] = field(default_factory=set)
    repaired: bool = False

    def check(self) -> None:
        if not self.authorize():
            raise Halt("权限已撤销或请求已取消")

    def model(self) -> None:
        self.check()
        if self.rounds >= MAX_ROUNDS:
            raise Halt("达到模型请求上限")
        self.rounds += 1

    @telemetry.span('harness.tool')
    def tool(self, name: str) -> None:
        self.check()
        if len(self.tools) >= MAX_TOOLS:
            raise Halt("达到工具调用上限")
        if name in self.tools:
            raise Halt("禁止重复调用工具")
        self.tools.add(name)

    def repair(self) -> None:
        if self.repaired:
            raise Halt("已用完参数修正次数")
        self.repaired = True
