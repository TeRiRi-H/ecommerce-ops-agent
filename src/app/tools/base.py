from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

StateType = TypeVar("StateType")
InputType = TypeVar("InputType", bound=BaseModel)
OutputType = TypeVar("OutputType")


class BaseTool(
    ABC, BaseModel, Generic[StateType, InputType, OutputType]
):
    name: str
    description: str
    input_schema: type[InputType]

    @abstractmethod
    async def __call__(
        self, input_data: InputType, state: StateType
    ) -> OutputType:
        pass
