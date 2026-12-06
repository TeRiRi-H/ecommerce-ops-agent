from typing import Literal, TypeAlias

from pydantic import BaseModel

InterruptPolicy: TypeAlias = Literal["never", "final", "always"]


class QueryExecutorHumanFeedback(BaseModel):
    query: str
    reason: str | None = None
