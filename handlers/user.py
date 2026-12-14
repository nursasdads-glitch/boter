from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from admins import AdminBook, effective_role
from cats import CATEGORIES, KINDS, full_label
from config import Config
from db import JsonStorage
from keyboards import (
    categories_keyboard,
    files_keyboard,
    gate_text,
    subscribe_keyboard,
    types_keyboard,
)
from utils import SubscriptionChecker

router = Router(name="user")

WELCOME = (
    "<b>🎮 CrackArch</b>\n\n"
    "Читы и ресурспаки для Minecraft: Java и Bedrock Edition.\n"
    "Выбери версию игры 👇"
)


def _menu_markup(
    config: Config, storage: JsonStorage, user_id: int | None = None
):
    return categories_keyboard(config, storage.category_counts(), user_id=user_id)


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    config: Config,
    checker: SubscriptionChecker,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    await state.clear()
    if message.from_user:
        storage.remember_user(
            message.from_user.id,
            message.from_user.username,
            message.from_user.full_name,
        )

    user_id = message.from_user.id if message.from_user else None
    is_admin = (
        effective_role(
            user_id, admins, storage.owner_id, config.admin_ids
        )
        is not None
        if user_id is not None
        else False
    )
    if (
        not is_admin
        and user_id is not None
        and not await checker.is_subscribed(user_id, use_cache=False)
    ):
        await message.answer(
            gate_text(config), reply_markup=subscribe_keyboard(config)
        )
        return

    await message.answer(
        WELCOME, reply_markup=_menu_markup(config, storage, user_id=user_id)
    )


@router.message(Command("myid"))
async def cmd_myid(message: Message) -> None:
    """ID нужен, чтобы главный админ добавил тебя в admins.txt."""
    user = message.from_user
    if user is None:
        return
    username = f"@{user.username}" if user.username else "без username"
    await message.answer(
        f"🪪 Твой ID: <code>{user.id}</code>\n"
        f"{escape(user.full_name)} · {escape(username)}\n\n"
        "Отправь этот ID главному админу — он выдаст права."
    )


@router.callback_query(F.data == "check_sub")
async def check_sub(
    cb: CallbackQuery,
    config: Config,
    checker: SubscriptionChecker,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    user_id = cb.from_user.id
    checker.forget(user_id)

    allowed = (
        effective_role(
            user_id, admins, storage.owner_id, config.admin_ids
        )
        is not None
    ) or await checker.is_subscribed(user_id, use_cache=False)
    if not allowed:
        await cb.answer("Ты ещё не подписался на все каналы 🙃", show_alert=True)
        if cb.message:
            await cb.message.answer(
                gate_text(config), reply_markup=subscribe_keyboard(config)
            )
        return

    await cb.answer("Подписка подтверждена ✅")
    markup = _menu_markup(config, storage, user_id=user_id)
    if cb.message:
        try:
            await cb.message.edit_text(WELCOME, reply_markup=markup)
        except TelegramBadRequest:
            await cb.message.answer(WELCOME, reply_markup=markup)


@router.callback_query(F.data == "cat:back")
async def back_to_categories(
    cb: CallbackQuery, config: Config, storage: JsonStorage
) -> None:
    markup = _menu_markup(config, storage, user_id=cb.from_user.id)
    if cb.message:
        try:
            await cb.message.edit_text(WELCOME, reply_markup=markup)
        except TelegramBadRequest:
            await cb.message.answer(WELCOME, reply_markup=markup)
    await cb.answer()


@router.callback_query(F.data.startswith("cat:"))
async def open_category(
    cb: CallbackQuery, config: Config, storage: JsonStorage
) -> None:
    code = cb.data.split(":", 1)[1]
    meta = CATEGORIES.get(code)
    if meta is None:
        await cb.answer("Неизвестная категория", show_alert=True)
        return

    header = (
        f"<b>{meta['emoji']} {escape(meta['title'])}</b>\n\n"
        "Что смотрим — читы или ресурспаки? 👇"
    )
    markup = types_keyboard(config, code, storage.kind_counts(code))

    if cb.message:
        try:
            await cb.message.edit_text(header, reply_markup=markup)
        except TelegramBadRequest:
            await cb.message.answer(header, reply_markup=markup)
    await cb.answer()


@router.callback_query(F.data.startswith("kindback:"))
async def back_to_types(
    cb: CallbackQuery, config: Config, storage: JsonStorage
) -> None:
    code = cb.data.split(":", 1)[1]
    meta = CATEGORIES.get(code)
    if meta is None:
        await cb.answer("Неизвестная категория", show_alert=True)
        return

    header = (
        f"<b>{meta['emoji']} {escape(meta['title'])}</b>\n\n"
        "Что смотрим — читы или ресурспаки? 👇"
    )
    markup = types_keyboard(config, code, storage.kind_counts(code))
    if cb.message:
        try:
            await cb.message.edit_text(header, reply_markup=markup)
        except TelegramBadRequest:
            await cb.message.answer(header, reply_markup=markup)
    await cb.answer()


@router.callback_query(F.data.startswith("kind:"))
async def open_kind(
    cb: CallbackQuery, config: Config, storage: JsonStorage
) -> None:
    parts = (cb.data or "").split(":")
    if len(parts) != 3:
        await cb.answer("Некорректная кнопка", show_alert=True)
        return
    _, category, kind = parts
    meta = CATEGORIES.get(category)
    kind_meta = KINDS.get(kind)
    if meta is None or kind_meta is None:
        await cb.answer("Неизвестный раздел", show_alert=True)
        return

    items = storage.cheats(category, kind)
    header = (
        f"<b>{meta['emoji']} {escape(meta['title'])} · "
        f"{kind_meta['emoji']} {escape(kind_meta['title'])}</b>\n\n"
    )
    header += "Выбери файл 👇" if items else "Тут пока пусто — файлы скоро появятся."
    markup = files_keyboard(config, items, category, kind)

    if cb.message:
        try:
            await cb.message.edit_text(header, reply_markup=markup)
        except TelegramBadRequest:
            await cb.message.answer(header, reply_markup=markup)
    await cb.answer()


@router.callback_query(F.data.startswith("cheat:"))
async def send_cheat(cb: CallbackQuery, storage: JsonStorage, bot: Bot) -> None:
    try:
        cheat_id = int(cb.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await cb.answer("Некорректный ID", show_alert=True)
        return

    cheat = storage.get_cheat(cheat_id)
    if not cheat:
        await cb.answer("Этот файл уже удалён", show_alert=True)
        return

    await cb.answer("Отправляю файл…")
    caption = (
        f"<b>{escape(cheat['name'])}</b>\n"
        f"{escape(full_label(cheat.get('category', ''), cheat.get('kind', '')))}"
    )
    try:
        await bot.send_document(
            cb.from_user.id,
            cheat["file_id"],
            caption=caption,
        )
    except TelegramBadRequest:
        if cb.message:
            await cb.message.answer("Не удалось отправить файл, попробуй позже.")
        return

    # считаем только реально доставленные файлы
    storage.log_download(cheat_id, cb.from_user.id)