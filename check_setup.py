"""Диагностика: токен бота, доступность каналов и права бота в них."""

import asyncio

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest, TelegramUnauthorizedError

from config import Config


async def check_channel(bot: Bot, me_id: int, ref) -> bool:
    """Проверяет один обязательный канал. True — всё в порядке."""
    label = f"{ref.title} ({ref.chat_id})"
    print(f"\n--- {label}")
    print(f"    ссылка: {ref.url}")

    try:
        chat = await bot.get_chat(ref.chat_id)
    except TelegramBadRequest as exc:
        print(f"[FAIL] Канал недоступен: {exc.message}")
        return False

    print(f"[OK] Канал найден: {chat.title} (@{chat.username}) id={chat.id}")

    try:
        member = await bot.get_chat_member(chat_id=chat.id, user_id=me_id)
    except TelegramBadRequest as exc:
        print(f"[FAIL] Не могу проверить права в канале: {exc.message}")
        print("       Бот должен быть добавлен в канал (лучше админом).")
        return False

    print(f"[OK] Статус бота в канале: {member.status}")
    if member.status not in {
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.CREATOR,
    }:
        print("[WARN] Бот НЕ админ канала — проверка подписки может падать!")
        return False

    return True


async def main() -> None:
    config = Config.from_env()
    bot = Bot(token=config.bot_token)
    try:
        me = await bot.get_me()
        print(f"[OK] Бот: @{me.username} (id {me.id}, имя: {me.first_name})")
        print(f"Обязательных каналов: {len(config.required_channels)}")

        results = []
        for ref in config.required_channels:
            results.append(await check_channel(bot, me.id, ref))

        print("\n=== ИТОГ ===")
        if all(results):
            print(f"[OK] Бот админ во всех каналах ({len(results)}).")
        else:
            bad = sum(1 for ok in results if not ok)
            print(f"[WARN] Проблемных каналов: {bad} из {len(results)}.")
            print("       Пока бот не админ в канале, подписка считается непройденной.")

    except TelegramUnauthorizedError:
        print("[FAIL] Токен бота неверный или отозван")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
