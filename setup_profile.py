"""Настройка профиля бота: имя, описания, команды и аватарка."""

import asyncio
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BotCommand, FSInputFile, InputProfilePhotoStatic

from config import Config

BASE_DIR = Path(__file__).resolve().parent

NAME = "CrackArch"
SHORT = (
    "Читы и кряки для Minecraft: Java и Bedrock Edition. "
    "Подпишись на 2 канала — забирай файлы бесплатно."
)


def build_description(config: Config) -> str:
    """Описание бота со ссылками на все обязательные каналы."""
    channels = "\n".join(f"• {ref.title}: {ref.url}" for ref in config.required_channels)
    return (
        "CrackArch — бот с читами для Minecraft (Java и Bedrock Edition).\n\n"
        "Что внутри:\n"
        "• Кряки популярных читов и клиентов\n"
        "• Читы для Bedrock Edition (телефон и ПК)\n"
        "• Обновления под новые версии игры\n"
        "• Скачивание прямо в Telegram, без ожиданий и рекламы\n\n"
        "Доступ: подписка на каналы\n"
        f"{channels}\n"
        "Жми Start → подпишись на все → «Проверить подписку» → забирай файлы."
    )


COMMANDS = [
    BotCommand(command="start", description="Открыть меню с файлами"),
    BotCommand(command="myid", description="Показать свой Telegram ID"),
]


async def _set_photo(bot: Bot, icon: Path) -> str:
    try:
        await bot.set_my_profile_photo(
            photo=InputProfilePhotoStatic(photo=FSInputFile(icon))
        )
        return f"OK ({icon.suffix.lstrip('.').lower() or 'file'})"
    except Exception as exc:  # noqa: BLE001
        png_error = f"{type(exc).__name__}: {exc}"

    try:
        from PIL import Image

        jpg = icon.with_suffix(".jpg")
        Image.open(icon).convert("RGB").save(jpg, "JPEG", quality=95)
        await bot.set_my_profile_photo(
            photo=InputProfilePhotoStatic(photo=FSInputFile(jpg))
        )
        return "OK (jpg)"
    except Exception as exc:  # noqa: BLE001
        return f"FAIL | png: {png_error[:160]} | jpg: {type(exc).__name__}: {exc}"[:400]


async def main() -> None:
    config = Config.from_env()
    bot = Bot(token=config.bot_token)
    try:
        me = await bot.get_me()
        print(f"current name: {me.first_name!r}")

        if me.first_name != NAME:
            try:
                await bot.set_my_name(name=NAME)
                print("name: OK")
            except TelegramBadRequest as exc:
                print("name: FAIL", exc.message)
        else:
            print("name: already set")

        for label, coro in (
            (
                "short description",
                bot.set_my_short_description(short_description=SHORT),
            ),
            (
                "description",
                bot.set_my_description(description=build_description(config)),
            ),
            ("commands", bot.set_my_commands(COMMANDS)),
        ):
            try:
                await coro
                print(f"{label}: OK")
            except TelegramBadRequest as exc:
                print(f"{label}: FAIL {exc.message}")

        avatar = BASE_DIR / "data" / "avatar.jpg"
        icon = avatar if avatar.exists() else BASE_DIR / "data" / "icon.png"
        if icon.exists():
            print("profile photo:", await _set_photo(bot, icon))
        else:
            print("profile photo: skipped (data/avatar.jpg missing)")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
