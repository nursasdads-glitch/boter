"""Безопасное редактирование сообщений Telegram.

Проблема: после фото/документа у сообщения нет text → edit_text падает
с «there is no text in the message to edit», а delete+answer убивает
«главное окно» и ломает навигацию «Назад».

Правило: пытаемся edit_text; если нельзя — edit_caption; если и это
нельзя — отправляем НОВОЕ сообщение, старое НЕ трогаем.
"""

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message


async def safe_edit(
    target: Message | CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    parse_mode: str | None = "HTML",
) -> Message | None:
    """Редактирует сообщение на месте. Не удаляет предыдущее."""
    msg: Message | None
    if isinstance(target, CallbackQuery):
        msg = target.message
        try:
            await target.answer()
        except TelegramBadRequest:
            pass
    else:
        msg = target

    if msg is None:
        return None

    # 1) обычный текст
    try:
        return await msg.edit_text(
            text, reply_markup=reply_markup, parse_mode=parse_mode
        )
    except TelegramBadRequest as exc:
        err = (exc.message or "").lower()
        # «message is not modified» — уже то же самое, ок
        if "message is not modified" in err:
            return msg
        # нет текста (фото/док) — пробуем caption
        if "no text" in err or "there is no text" in err:
            try:
                return await msg.edit_caption(
                    caption=text, reply_markup=reply_markup, parse_mode=parse_mode
                )
            except TelegramBadRequest:
                pass
        # нельзя редактировать (старое, чужое и т.п.) — шлём новое, НЕ удаляя
        try:
            return await msg.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        except TelegramBadRequest:
            return None
    except Exception:
        try:
            return await msg.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        except Exception:
            return None
