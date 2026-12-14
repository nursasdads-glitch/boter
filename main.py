import asyncio
import logging
import socket

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from admins import AdminBook
from config import Config
from db import JsonStorage
from handlers import admin, user
from handlers.subs import router as subs_router
from middlewares import SubscriptionMiddleware, ThrottleMiddleware
from utils import SubscriptionChecker


_instance_socket: socket.socket | None = None


def acquire_single_instance(port: int = 47832) -> None:
    global _instance_socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
        sock.listen(1)
    except OSError:
        logging.error(
            "Бот уже запущен другим процессом. Закрой его и запусти заново "
            "(или проверь окно run_bot.bat)."
        )
        raise SystemExit(1)
    _instance_socket = sock


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    acquire_single_instance()

    config = Config.from_env()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    storage = JsonStorage(config.data_path)

    def _active_channel_ids():
        flags = storage.subscription_flags()
        return config.active_required_channel_ids(flags)

    checker = SubscriptionChecker(
        bot,
        admin_ids=config.admin_ids,
        channels_provider=_active_channel_ids,
    )
    admins = AdminBook(config.data_path.parent.parent / "admins.txt")

    for problem in admins.errors:
        logging.warning("admins.txt: %s", problem)

    dp["storage"] = storage
    dp["config"] = config
    dp["checker"] = checker
    dp["admins"] = admins

    throttle = ThrottleMiddleware(
        config.cooldown_seconds, config, storage, admins
    )
    dp.message.middleware(throttle)
    dp.callback_query.middleware(throttle)

    sub_middleware = SubscriptionMiddleware(checker, config, storage, admins)
    dp.message.middleware(sub_middleware)
    dp.callback_query.middleware(sub_middleware)

    # подписки — отдельный роутер (кнопка 🔒 Подписки в админ-панели)
    dp.include_router(subs_router)
    dp.include_router(admin.router)
    dp.include_router(user.router)

    me = await bot.get_me()
    logging.info("Бот @%s запущен", me.username)

    flags = storage.subscription_flags()
    active = config.active_required_channels(flags)
    if active:
        for channel in active:
            logging.info("Обязательная подписка: %s", channel.title)
    else:
        logging.info("Обязательная подписка выключена — доступ без подписки")
    for ref in config.configured_channels:
        on = flags.get(ref.key, True)
        logging.info("Канал %s %s — %s", ref.key, ref.title, "вкл" if on else "выкл")
    for problem in await checker.audit():
        logging.warning("Проверка подписки: %s", problem)

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("Бот остановлен")
