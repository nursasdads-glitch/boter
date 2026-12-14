import logging
import time
from collections.abc import Callable, Iterable

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest

log = logging.getLogger(__name__)


class SubscriptionChecker:
    """Проверка подписки с кэшем. channels_provider — актуальный список chat_id."""

    def __init__(
        self,
        bot: Bot,
        channel_ids: int | str | Iterable[int | str] | None = None,
        admin_ids: tuple[int, ...] = (),
        cache_ttl: int = 60,
        channels_provider: Callable[[], Iterable[int | str]] | None = None,
    ) -> None:
        self._bot = bot
        self._admin_ids = set(admin_ids)
        self._cache_ttl = cache_ttl
        self._cache: dict[int, tuple[float, bool]] = {}
        if channels_provider is not None:
            self._channels_provider = channels_provider
        else:
            if channel_ids is None:
                channel_ids = ()
            if isinstance(channel_ids, (int, str)):
                channel_ids = (channel_ids,)
            fixed = tuple(channel_ids)
            self._channels_provider = lambda: fixed

    def current_channels(self) -> tuple[int | str, ...]:
        return tuple(self._channels_provider() or ())

    async def is_subscribed(self, user_id: int, *, use_cache: bool = True) -> bool:
        if user_id in self._admin_ids:
            return True

        channels = self.current_channels()
        if not channels:
            return True

        now = time.monotonic()
        cached = self._cache.get(user_id)
        if use_cache and cached and now - cached[0] < self._cache_ttl:
            return cached[1]

        for chat_id in channels:
            if not await self._check_channel(chat_id, user_id):
                self._cache[user_id] = (now, False)
                return False

        self._cache[user_id] = (now, True)
        return True

    async def _check_channel(self, chat_id: int | str, user_id: int) -> bool:
        try:
            member = await self._bot.get_chat_member(chat_id=chat_id, user_id=user_id)
        except TelegramBadRequest as exc:
            if "member list is inaccessible" in exc.message:
                log.error(
                    "Бот не администратор канала %s: Telegram не даёт проверять "
                    "участников. Выдай боту права администратора канала.",
                    chat_id,
                )
            else:
                log.warning(
                    "get_chat_member не сработал для %s / user_id=%s: %s",
                    chat_id,
                    user_id,
                    exc.message,
                )
            return False

        allowed = member.status in {
            ChatMemberStatus.CREATOR,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.MEMBER,
        }
        if not allowed and member.status == ChatMemberStatus.RESTRICTED:
            allowed = bool(getattr(member, "is_member", False))
        return allowed

    async def audit(self) -> list[str]:
        problems: list[str] = []
        me = await self._bot.get_me()
        for chat_id in self.current_channels():
            try:
                member = await self._bot.get_chat_member(chat_id=chat_id, user_id=me.id)
            except TelegramBadRequest as exc:
                problems.append(f"{chat_id}: {exc.message}")
                continue
            if member.status not in {
                ChatMemberStatus.ADMINISTRATOR,
                ChatMemberStatus.CREATOR,
            }:
                problems.append(
                    f"{chat_id}: бот не админ канала (статус {member.status}), "
                    "проверка подписки вернёт отказ"
                )
        return problems

    def forget(self, user_id: int) -> None:
        self._cache.pop(user_id, None)

    def clear_cache(self) -> None:
        self._cache.clear()
