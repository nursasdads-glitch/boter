import math
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message, TelegramObject

from admins import AdminBook, effective_role
from config import Config
from db import JsonStorage
from keyboards import gate_text, subscribe_keyboard
from utils import SubscriptionChecker


class ThrottleMiddleware(BaseMiddleware):
    def __init__(
        self,
        seconds: int,
        config: Config,
        storage: JsonStorage,
        admins: AdminBook,
    ) -> None:
        self._seconds = seconds
        self._config = config
        self._storage = storage
        self._admins = admins
        self._last: dict[int, float] = {}

    def _is_admin(self, user_id: int) -> bool:
        return (
            effective_role(
                user_id,
                self._admins,
                self._storage.owner_id,
                self._config.admin_ids,
            )
            is not None
        )

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        if self._seconds <= 0 or user is None:
            return await handler(event, data)

        if self._is_admin(user.id):
            return await handler(event, data)

        now = time.monotonic()
        last = self._last.get(user.id)
        if last is not None:
            wait = self._seconds - (now - last)
            if wait > 0:
                if isinstance(event, CallbackQuery):
                    try:
                        await event.answer(
                            f"⏳ Не так быстро. Подожди ещё {math.ceil(wait)} сек."
                        )
                    except TelegramBadRequest:
                        pass
                return None

        self._last[user.id] = now

        if len(self._last) > 5000:
            cutoff = now - self._seconds * 4
            self._last = {k: v for k, v in self._last.items() if v > cutoff}

        return await handler(event, data)


class SubscriptionMiddleware(BaseMiddleware):
    def __init__(
        self,
        checker: SubscriptionChecker,
        config: Config,
        storage: JsonStorage,
        admins: AdminBook,
    ) -> None:
        self._checker = checker
        self._config = config
        self._storage = storage
        self._admins = admins

    def _is_admin(self, user_id: int) -> bool:
        return (
            effective_role(
                user_id,
                self._admins,
                self._storage.owner_id,
                self._config.admin_ids,
            )
            is not None
        )

    def _active_channels(self):
        # если в storage ещё нет subscription_flags — fallback на все каналы
        flags = None
        if hasattr(self._storage, "subscription_flags"):
            flags = self._storage.subscription_flags()
        if flags is not None and hasattr(self._config, "active_required_channels"):
            return self._config.active_required_channels(flags)
        return self._config.required_channels

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not self._needs_check(event):
            return await handler(event, data)

        user_id = event.from_user.id

        if self._is_admin(user_id):
            return await handler(event, data)

        if await self._checker.is_subscribed(user_id):
            return await handler(event, data)

        self._checker.forget(user_id)
        await self._send_gate(event)
        return None

    async def _send_gate(self, event: TelegramObject) -> None:
        channels = self._active_channels()
        keyboard = subscribe_keyboard(channels)
        text = gate_text(channels)

        if isinstance(event, CallbackQuery):
            try:
                await event.answer("Сначала подпишись на каналы!", show_alert=True)
            except TelegramBadRequest:
                pass
            if event.message:
                await event.message.answer(text, reply_markup=keyboard)
        elif isinstance(event, Message):
            await event.answer(text, reply_markup=keyboard)

    @staticmethod
    def _needs_check(event: TelegramObject) -> bool:
        if isinstance(event, Message):
            chat = getattr(event, "chat", None)
            if not chat or chat.type != "private":
                return False
            text = event.text or ""
            return not text.startswith(("/start", "/myid"))
        if isinstance(event, CallbackQuery):
            if not event.message or event.message.chat.type != "private":
                return False
            data = event.data or ""
            if data == "check_sub" or data.startswith("admin:"):
                return False
            return True
        return False
