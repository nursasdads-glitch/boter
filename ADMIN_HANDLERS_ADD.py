"""ВСТАВЬ в handlers/admin.py.

1) Импорты (добавь к существующим):
    from keyboards import (
        ...
        subscription_settings_keyboard,
        subscription_settings_text,
        admin_panel_keyboard,  # уже есть
    )
    from tg_safe import safe_edit
    from admins import permissions_of

2) Хендлеры ниже — целиком.

3) ВАЖНО: везде где у тебя сейчас
       await cb.message.edit_text(...)
   или
       await cb.message.delete() + answer(...)
   для «Назад» / панели / меню — замени на:
       await safe_edit(cb, text, reply_markup=kb)

   Именно delete() ломает «главное окно» и навигацию.
"""

from aiogram import F
from aiogram.types import CallbackQuery

from admins import AdminBook, permissions_of
from config import Config
from db import JsonStorage
from keyboards import (
    admin_panel_keyboard,
    subscription_settings_keyboard,
    subscription_settings_text,
)
from tg_safe import safe_edit
from utils import SubscriptionChecker

# router = ... уже объявлен в admin.py


@router.callback_query(F.data == "admin:subs")
async def admin_subs_open(
    cb: CallbackQuery,
    storage: JsonStorage,
    config: Config,
    admins: AdminBook,
):
    perms = permissions_of(cb.from_user.id, admins, storage.owner_id, config.admin_ids)
    if "add" not in perms and "admins" not in perms:
        await cb.answer("Недостаточно прав", show_alert=True)
        return

    flags = storage.subscription_flags()
    text = subscription_settings_text(config, flags)
    kb = subscription_settings_keyboard(config, flags)
    await safe_edit(cb, text, reply_markup=kb)


@router.callback_query(F.data.startswith("admin:sub:toggle:"))
async def admin_subs_toggle(
    cb: CallbackQuery,
    storage: JsonStorage,
    config: Config,
    admins: AdminBook,
    checker: SubscriptionChecker,
):
    perms = permissions_of(cb.from_user.id, admins, storage.owner_id, config.admin_ids)
    if "add" not in perms and "admins" not in perms:
        await cb.answer("Недостаточно прав", show_alert=True)
        return

    key = (cb.data or "").rsplit(":", 1)[-1]
    if key not in ("main", "second"):
        await cb.answer("Неизвестный канал", show_alert=True)
        return

    configured = {ref.key for ref in config.configured_channels}
    if key not in configured:
        await cb.answer(
            "Канал 2 не задан в .env (PARTNER_CHANNEL_ID / URL)",
            show_alert=True,
        )
        return

    flags = storage.toggle_subscription(key)
    if hasattr(checker, "clear_cache"):
        checker.clear_cache()

    on = flags.get(key, True)
    try:
        await cb.answer("Включено ✅" if on else "Выключено ❌")
    except Exception:
        pass

    text = subscription_settings_text(config, flags)
    kb = subscription_settings_keyboard(config, flags)
    await safe_edit(cb, text, reply_markup=kb)


# Пример исправления back_to_panel (у тебя падало edit_text на фото):
#
# @router.callback_query(F.data == "admin:panel")
# async def back_to_panel(cb: CallbackQuery, ...):
#     perms = permissions_of(...)
#     text = "🛠 <b>Админ-панель</b>"
#     kb = admin_panel_keyboard(perms)
#     await safe_edit(cb, text, reply_markup=kb)   # ← вместо edit_text / delete
