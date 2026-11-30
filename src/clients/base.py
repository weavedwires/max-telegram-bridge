from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable

from models import UnifiedMessage

class UnifiedClient(ABC):
    def __init__(self) -> None:
        self._on_message: Callable[[UnifiedMessage], Awaitable[None]] | None = None

    def on_message(self, callback: Callable[[UnifiedMessage], Awaitable[None]]) -> None:
        self._on_message = callback

    @abstractmethod
    async def connect(self) -> None:
        ...

    @abstractmethod
    async def send(self, chat_id: int, message: UnifiedMessage) -> None:
        ...

    @abstractmethod
    async def send_text(self, chat_id: int, text: str) -> None:
        ...

    @abstractmethod
    async def check_read(self, chat_id: int) -> None:
        ...

    @abstractmethod
    async def start_polling(self) -> None:
        ...
