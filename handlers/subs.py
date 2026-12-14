"""Управление обязательной подпиской на каналы из админ-панели.

Подключается отдельным роутером в main.py:
    from handlers.subs import router as subs_router
    dp.include_router(subs_router)

Кнопки:
  admin:subs              — экран вкл/выкл
  admin:sub:toggle:main   — переключить канал 1
  admin:sub:toggle:second — переключить канал 2
"""

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from admins import AdminBook, permissions_of
from config import Config
from db import JsonStorage
from keyboards import (
    admin_panel_keyboard,
    subscription_settings_keyboard,
    subscription_settings_text,
)
from utils import SubscriptionChecker

router = Router(name="subs")


async def _safe_edit(cb: CallbackQuery, text: str, reply_markup=None) -> None:
    """Правит сообщение на месте, не удаляет предыдущее."""
    msg = cb.message
    if msg is None:
        return
    try:
        await cb.answer()
    except TelegramBadRequest:
        pass

    try:
        await msg.edit_text(text, reply_markup=reply_markup)
        return
    except TelegramBadRequest as exc:
        err = (exc.message or "").lower()
        if "message is not modified" in err:
            return
        if "no text" in err or "there is no text" in err:
            try:
                await msg.edit_caption(caption=text, reply_markup=reply_markup)
                return
            except TelegramBadRequest:
                pass
    # fallback: новое сообщение, старое не трогаем
    try:
        await msg.answer(text, reply_markup=reply_markup)
    except TelegramBadRequest:
        pass


def _can_manage(user_id: int, admins: AdminBook, storage: JsonStorage, config: Config) -> bool:
    perms = permissions_of(user_id, admins, storage.owner_id, config.admin_ids)
    return "add" in perms or "admins" in perms


@router.callback_query(F.data == "admin:subs")
async def open_subs(
    cb: CallbackQuery,
    storage: JsonStorage,
    config: Config,
    admins: AdminBook,
):
    if not _can_manage(cb.from_user.id, admins, storage, config):
        await cb.answer("Недостаточно прав", show_alert=True)
        return

    flags = storage.subscription_flags()
    text = subscription_settings_text(config, flags)
    kb = subscription_settings_keyboard(config, flags)
    await _safe_edit(cb, text, kb)


@router.callback_query(F.data.startswith("admin:sub:toggle:"))
async def toggle_sub(
    cb: CallbackQuery,
    storage: JsonStorage,
    config: Config,
    admins: AdminBook,
    checker: SubscriptionChecker,
):
    if not _can_manage(cb.from_user.id, admins, storage, config):
        await cb.answer("Недостаточно прав", show_alert=True)
        return

    key = (cb.data or "").rsplit(":", 1)[-1]
    if key not in ("main", "second"):
        await cb.answer("Неизвестный канал", show_alert=True)
        return

    configured = {ref.key for ref in config.configured_channels}
    if key not in configured:
        await cb.answer(
            "Канал не задан в .env. Для канала 2 укажи PARTNER_CHANNEL_ID и URL.",
            show_alert=True,
        )
        return

    flags = storage.toggle_subscription(key)
    if hasattr(checker, "clear_cache"):
        checker.clear_cache()

    on = flags.get(key, True)
    try:
        await cb.answer("Подписка ВКЛ ✅" if on else "Подписка ВЫКЛ ❌")
    except TelegramBadRequest:
        pass

    text = subscription_settings_text(config, flags)
    kb = subscription_settings_keyboard(config, flags)
    await _safe_edit(cb, text, kb)
