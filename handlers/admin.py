import asyncio
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import BaseFilter, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)

from admins import (
    PERMISSIONS,
    ROLE_TITLES,
    AdminBook,
    effective_role,
    permissions_of,
)
from cats import CATEGORIES, DEFAULT_CATEGORY, DEFAULT_KIND, KINDS, full_label, kind_emoji
from chart import build_downloads_chart
from config import Config
from db import JsonStorage
from keyboards import (
    admin_category_keyboard,
    admin_panel_keyboard,
    admin_remove_keyboard,
    admin_roles_keyboard,
    admin_type_keyboard,
    admins_keyboard,
    cheat_delete_keyboard,
)

router = Router(name="admin")
log = logging.getLogger(__name__)

PANEL_TEXT = "<b>🛠 Админ-панель CrackArch</b>\n\nВыбери действие:"
MAX_ADMIN_ID_LEN = 16


async def _replace_message(
    message: Message | None, text: str, markup: InlineKeyboardMarkup | None = None
) -> None:
    """Заменяет сообщение текстом, даже если оно с фото (статистика).

    Telegram не даёт сделать edit_text у сообщения с фото — его нужно
    удалить и отправить новое.
    """
    if message is None:
        return
    if message.photo or message.document or message.video or message.animation:
        try:
            await message.delete()
        except TelegramBadRequest:
            pass
        await message.answer(text, reply_markup=markup)
        return
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await message.answer(text, reply_markup=markup)


class NeedPerm(BaseFilter):
    """Пускать только админов с конкретным правом (см. admins.PERMISSIONS)."""

    def __init__(self, permission: str) -> None:
        self.permission = permission

    async def __call__(
        self,
        event: Message | CallbackQuery,
        admins: AdminBook,
        config: Config,
        storage: JsonStorage,
    ) -> bool:
        user = getattr(event, "from_user", None)
        if user is None:
            return False
        return self.permission in permissions_of(
            user.id, admins, storage.owner_id, config.admin_ids
        )


class NotCommand(BaseFilter):
    """Текст, который не начинается со слеша — чтобы /start не съедался FSM."""

    async def __call__(self, message: Message) -> bool:
        return not (message.text or "").startswith("/")


class AddCheat(StatesGroup):
    category = State()
    kind = State()
    name = State()
    file = State()


class AdminManage(StatesGroup):
    add_role = State()
    add_id = State()


class Broadcast(StatesGroup):
    text = State()


# ---------------------------------------------------------------- помощники

def _role(
    user_id: int, admins: AdminBook, config: Config, storage: JsonStorage
) -> str | None:
    return effective_role(user_id, admins, storage.owner_id, config.admin_ids)


def _can(
    user_id: int, admins: AdminBook, config: Config, storage: JsonStorage
) -> frozenset[str]:
    return permissions_of(user_id, admins, storage.owner_id, config.admin_ids)


async def _restore_panel(
    message: Message,
    role: str | None,
) -> None:
    can = PERMISSIONS.get(role or "", frozenset())
    await message.answer(PANEL_TEXT, reply_markup=admin_panel_keyboard(can))


def _admins_view(book: AdminBook) -> str:
    book.reload()
    lines = [
        "<b>👥 Админы CrackArch</b>",
        "",
        f"Файл: <code>{escape(str(book.path))}</code>",
        "",
    ]
    for admin in book.entries():
        note = f" · {escape(admin.note)}" if admin.note else ""
        lines.append(f"{admin.title} — <code>{admin.user_id}</code>{note}")

    lines += [
        "",
        "<b>Права:</b>",
        "👑 owner — всё, только он выдаёт права",
        "🛠 admin — файлы, рассылка, статистика",
        "🧹 moder — удаление файлов и статистика",
    ]
    if book.errors:
        lines += ["", "<b>Ошибки в admins.txt:</b>"]
        lines += [f"• {escape(error)}" for error in book.errors]
    return "\n".join(lines)


def _parse_admin_id(raw: str) -> tuple[int, str] | None:
    text = raw.strip()
    if not text:
        return None
    if "|" in text:
        id_part, note = text.split("|", 1)
    else:
        parts = text.split(maxsplit=1)
        id_part = parts[0]
        note = parts[1] if len(parts) > 1 else ""
    id_part = id_part.strip().lstrip("+")
    if not id_part.isdigit() or not (5 <= len(id_part) <= MAX_ADMIN_ID_LEN):
        return None
    return int(id_part), note.strip()


# ---------------------------------------------------------------- вход

@router.message(Command("admin"))
async def admin_entry(
    message: Message,
    state: FSMContext,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    """Открывает панель. Самозахват — только если вообще нет владельца."""
    user = message.from_user
    if user is None:
        return
    await state.clear()

    role = _role(user.id, admins, config, storage)
    if role:
        await _restore_panel(message, role)
        return

    if admins.owner_id is None and storage.owner_id is None and not config.admin_ids:
        storage.claim_owner(user.id)
        admins.set_owner(user.id)
        await message.answer(
            "👑 Ты назначен главным админом.\n"
            f"Твой ID уже записан в <code>{escape(str(admins.path))}</code>.",
        )
        await _restore_panel(message, "owner")
        return

    await message.answer("⛔ У тебя нет доступа к админ-панели.")


@router.message(Command("cancel"), NeedPerm("panel"))
async def cancel(
    message: Message, state: FSMContext, config: Config, storage: JsonStorage, admins: AdminBook
) -> None:
    await state.clear()
    await message.answer("Отменено.")
    await _restore_panel(message, _role(message.from_user.id, admins, config, storage))


@router.callback_query(F.data == "admin:panel", NeedPerm("panel"))
async def back_to_panel(
    cb: CallbackQuery,
    state: FSMContext,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    await state.clear()
    role = _role(cb.from_user.id, admins, config, storage)
    await _replace_message(
        cb.message,
        PANEL_TEXT,
        admin_panel_keyboard(PERMISSIONS.get(role or "", frozenset())),
    )
    await cb.answer()


# ---------------------------------------------------------------- админы

@router.message(Command("admins"), NeedPerm("panel"))
async def cmd_admins(
    message: Message, config: Config, storage: JsonStorage, admins: AdminBook
) -> None:
    role = _role(message.from_user.id, admins, config, storage)
    markup = admins_keyboard() if role == "owner" else None
    await message.answer(_admins_view(admins), reply_markup=markup)


@router.message(Command("addadmin"), NeedPerm("admins"))
async def cmd_addadmin(
    message: Message,
    command: CommandObject,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    parts = (command.args or "").strip().split(maxsplit=2)
    if not parts:
        await message.answer(
            "Использование:\n"
            "<code>/addadmin ID admin</code> — полные права\n"
            "<code>/addadmin ID moder</code> — удаление + статистика\n"
            "Можно добавить заметку: <code>/addadmin ID admin Друг</code>"
        )
        return

    parsed = _parse_admin_id(parts[0])
    if parsed is None:
        await message.answer("Нужен числовой ID (5–16 цифр). Свой ID узнаётся командой /myid.")
        return
    user_id, note = parsed

    role = "admin"
    rest = parts[1:]
    if rest and rest[0].lower() in ("admin", "moder", "админ", "модер"):
        role = "moder" if rest[0].lower() in ("moder", "модер") else "admin"
        note = rest[1] if len(rest) > 1 else note
    elif rest:
        note = " ".join(rest)

    result = admins.add(user_id, role, note)
    await message.answer(f"✅ {escape(result)}")
    await _restore_panel(message, _role(message.from_user.id, admins, config, storage))


@router.message(Command("deladmin"), NeedPerm("admins"))
async def cmd_deladmin(
    message: Message,
    command: CommandObject,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    parsed = _parse_admin_id(command.args or "")
    if parsed is None:
        await message.answer("Использование: <code>/deladmin ID</code>")
        return
    result = admins.remove(parsed[0])
    await message.answer(f"✅ {escape(result)}")
    await _restore_panel(message, _role(message.from_user.id, admins, config, storage))


@router.message(Command("setowner"), NeedPerm("admins"))
async def cmd_setowner(
    message: Message,
    command: CommandObject,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    parts = (command.args or "").split()
    if len(parts) < 2 or parts[1].lower() not in ("confirm", "подтверждаю"):
        await message.answer(
            "Смена главного админа — необратимо для тебя.\n\n"
            "Использование: <code>/setowner ID confirm</code>\n"
            "Прежний владелец останется обычным админом."
        )
        return
    parsed = _parse_admin_id(parts[0])
    if parsed is None:
        await message.answer("Нужен числовой ID (5–16 цифр).")
        return

    result = admins.set_owner(parsed[0])
    await message.answer(f"👑 {escape(result)}")
    await _restore_panel(message, _role(message.from_user.id, admins, config, storage))


@router.callback_query(F.data == "admin:admins", NeedPerm("admins"))
async def admins_menu(
    cb: CallbackQuery, config: Config, storage: JsonStorage, admins: AdminBook
) -> None:
    if cb.message:
        await cb.message.edit_text(_admins_view(admins), reply_markup=admins_keyboard())
    await cb.answer()


@router.callback_query(F.data == "admin:adm:add", NeedPerm("admins"))
async def admin_add_start(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminManage.add_role)
    if cb.message:
        await cb.message.edit_text(
            "Кого добавляем?\n\n"
            "🛠 <b>Админ</b> — файлы, рассылка, статистика.\n"
            "🧹 <b>Модератор</b> — удаление файлов и статистика.",
            reply_markup=admin_roles_keyboard(),
        )
    await cb.answer()


@router.callback_query(
    AdminManage.add_role, F.data.startswith("admin:adm:role:"), NeedPerm("admins")
)
async def admin_add_role(cb: CallbackQuery, state: FSMContext) -> None:
    role = cb.data.rsplit(":", 1)[1]
    if role not in ("admin", "moder"):
        await cb.answer("Неизвестная роль", show_alert=True)
        return
    await state.update_data(admin_role=role)
    await state.set_state(AdminManage.add_id)
    if cb.message:
        await cb.message.edit_text(
            f"Роль: <b>{ROLE_TITLES[role]}</b>\n\n"
            "Отправь <b>ID</b> пользователя (число).\n"
            "Можно с заметкой: <code>123456789 | друг</code>\n\n"
            "/cancel — отмена."
        )
    await cb.answer()


@router.message(AdminManage.add_id, NotCommand(), NeedPerm("admins"))
async def admin_add_id(
    message: Message,
    state: FSMContext,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    parsed = _parse_admin_id(message.text or "")
    if parsed is None:
        await message.answer(
            "Это не похоже на ID. Нужно число из 5–16 цифр "
            "(свой ID можно узнать командой /myid)."
        )
        return

    user_id, note = parsed
    data = await state.get_data()
    role = data.get("admin_role", "admin")
    result = admins.add(user_id, role, note)
    await state.clear()
    await message.answer(f"✅ {escape(result)}")
    await _restore_panel(message, _role(message.from_user.id, admins, config, storage))


@router.callback_query(F.data == "admin:adm:del", NeedPerm("admins"))
async def admin_del_start(cb: CallbackQuery, admins: AdminBook) -> None:
    admins.reload()
    entries = [a for a in admins.entries() if a.role != "owner"]
    if not entries:
        await cb.answer("Кроме главного админа никого нет.", show_alert=True)
        return
    if cb.message:
        await cb.message.edit_text(
            "Нажми ❌ напротив того, кого снять с должности:",
            reply_markup=admin_remove_keyboard(entries),
        )
    await cb.answer()


@router.callback_query(F.data.startswith("admin:adm:rm:"), NeedPerm("admins"))
async def admin_remove(
    cb: CallbackQuery,
    config: Config,
    storage: JsonStorage,
    admins: AdminBook,
) -> None:
    raw = cb.data.rsplit(":", 1)[1]
    if not raw.isdigit():
        await cb.answer("Некорректный ID", show_alert=True)
        return

    result = admins.remove(int(raw))
    await cb.answer(result, show_alert=True)

    entries = [a for a in admins.entries() if a.role != "owner"]
    if not cb.message:
        return
    if not entries:
        await cb.message.edit_text(
            _admins_view(admins), reply_markup=admins_keyboard()
        )
        return
    await cb.message.edit_text(
        "Нажми ❌ напротив того, кого снять с должности:",
        reply_markup=admin_remove_keyboard(entries),
    )


# ---------------------------------------------------------------- добавление файла

@router.callback_query(F.data == "admin:add", NeedPerm("add"))
async def add_start(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddCheat.category)
    if cb.message:
        await cb.message.edit_text(
            "1️⃣ <b>Куда добавляем файл?</b>\n\nВыбери категорию:",
            reply_markup=admin_category_keyboard(),
        )
    await cb.answer()


@router.callback_query(AddCheat.category, F.data.startswith("admincat:"), NeedPerm("add"))
async def add_category(cb: CallbackQuery, state: FSMContext) -> None:
    code = cb.data.split(":", 1)[1]
    meta = CATEGORIES.get(code)
    if meta is None:
        await cb.answer("Неизвестная категория", show_alert=True)
        return

    await state.update_data(category=code)
    await state.set_state(AddCheat.kind)
    if cb.message:
        await cb.message.edit_text(
            f"Категория: <b>{meta['emoji']} {escape(meta['title'])}</b>\n\n"
            "2️⃣ <b>Что добавляем?</b>",
            reply_markup=admin_type_keyboard(code),
        )
    await cb.answer()


@router.callback_query(
    AddCheat.kind, F.data.startswith("admintype:"), NeedPerm("add")
)
async def add_kind(cb: CallbackQuery, state: FSMContext) -> None:
    parts = (cb.data or "").split(":")
    if len(parts) != 3:
        await cb.answer("Некорректная кнопка", show_alert=True)
        return
    _, category, kind = parts
    cat_meta = CATEGORIES.get(category)
    kind_meta = KINDS.get(kind)
    if cat_meta is None or kind_meta is None:
        await cb.answer("Неизвестный раздел", show_alert=True)
        return

    await state.update_data(category=category, kind=kind)
    await state.set_state(AddCheat.name)
    if cb.message:
        await cb.message.edit_text(
            f"Раздел: <b>{cat_meta['emoji']} {escape(cat_meta['title'])} · "
            f"{kind_meta['emoji']} {escape(kind_meta['title'])}</b>\n\n"
            "3️⃣ Отправь <b>название</b> файла "
            "(: <i></i>).\n\n"
            "/cancel — отмена."
        )
    await cb.answer()


@router.message(AddCheat.name, NotCommand(), NeedPerm("add"))
async def add_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer("Нужен текст. Отправь название.")
        return
    if len(name) > 500:
        await message.answer("Слишком длинное название, максимум 500 символа.")
        return

    await state.update_data(name=name)
    await state.set_state(AddCheat.file)
    await message.answer("4️⃣ Теперь отправь <b>файл</b> как документ.")


@router.message(AddCheat.file, F.document, NeedPerm("add"))
async def add_file(
    message: Message,
    state: FSMContext,
    storage: JsonStorage,
    config: Config,
    admins: AdminBook,
) -> None:
    data = await state.get_data()
    category = data.get("category", DEFAULT_CATEGORY)
    if category not in CATEGORIES:
        category = DEFAULT_CATEGORY
    kind = data.get("kind", DEFAULT_KIND)
    if kind not in KINDS:
        kind = DEFAULT_KIND

    cheat = storage.add_cheat(
        name=data.get("name", "Без названия"),
        file_id=message.document.file_id,
        added_by=message.from_user.id,
        category=category,
        kind=kind,
    )
    await state.clear()
    can = _can(message.from_user.id, admins, config, storage)
    await message.answer(
        f"✅ Добавлено: <b>{escape(cheat['name'])}</b> (#{cheat['id']})\n"
        f"{escape(full_label(cheat['category'], cheat['kind']))}",
        reply_markup=admin_panel_keyboard(can),
    )


@router.message(AddCheat.file, NotCommand(), NeedPerm("add"))
async def add_file_wrong(message: Message) -> None:
    await message.answer("Нужен именно файл (документ). Прикрепи его вложением.")


# ---------------------------------------------------------------- список / удаление

def _list_view(cheats: list[dict]) -> tuple[str, object]:
    lines = "\n".join(
        f"#{c['id']} · "
        f"{CATEGORIES.get(c.get('category', DEFAULT_CATEGORY), {}).get('emoji', '📦')}"
        f"{kind_emoji(c.get('kind', DEFAULT_KIND))} "
        f"{escape(c['name'])} · ⬇️ {int(c.get('downloads', 0))}"
        for c in cheats
    )
    return (
        f"<b>📦 Файлы:</b>\n\n{lines}\n\nНажми ❌, чтобы удалить.",
        cheat_delete_keyboard(cheats),
    )


@router.callback_query(F.data == "admin:list", NeedPerm("delete"))
async def list_cheats(cb: CallbackQuery, storage: JsonStorage) -> None:
    cheats = storage.cheats()
    if not cheats:
        await cb.answer("Список пуст", show_alert=True)
        return

    text, markup = _list_view(cheats)
    if cb.message:
        await cb.message.edit_text(text, reply_markup=markup)
    await cb.answer()


@router.callback_query(F.data.startswith("admin:del:"), NeedPerm("delete"))
async def delete_cheat(
    cb: CallbackQuery,
    storage: JsonStorage,
    config: Config,
    admins: AdminBook,
) -> None:
    try:
        cheat_id = int(cb.data.rsplit(":", 1)[1])
    except (IndexError, ValueError):
        await cb.answer("Некорректный ID", show_alert=True)
        return

    removed = storage.remove_cheat(cheat_id)
    await cb.answer("Удалено ✅" if removed else "Уже нет такого")

    cheats = storage.cheats()
    if not cb.message:
        return
    if not cheats:
        can = _can(cb.from_user.id, admins, config, storage)
        await cb.message.edit_text(
            "Список пуст.", reply_markup=admin_panel_keyboard(can)
        )
        return

    text, markup = _list_view(cheats)
    await cb.message.edit_text(text, reply_markup=markup)


# ---------------------------------------------------------------- статистика

@router.callback_query(F.data == "admin:stats", NeedPerm("stats"))
async def show_stats(cb: CallbackQuery, storage: JsonStorage) -> None:
    s = storage.stats()
    counts = storage.category_counts()
    top = storage.top_cheats(7)

    lines = [
        "<b>📊 Статистика CrackArch</b>",
        "",
        f"👥 Пользователей: {s['users']}",
        f"📦 Файлов: {s['cheats']}",
        f"⬇️ Скачиваний: <b>{s['downloads']}</b>",
    ]

    if counts:
        parts = [
            f"{CATEGORIES[c]['emoji']} {n}"
            for c, n in counts.items()
            if c in CATEGORIES and n
        ]
        if parts:
            lines += ["", "По категориям: " + " · ".join(parts)]

    kind_counts = s.get("kinds") or {}
    kind_parts = [
        f"{KINDS[k]['emoji']} {n}" for k, n in kind_counts.items() if k in KINDS and n
    ]
    if kind_parts:
        lines += ["По типам: " + " · ".join(kind_parts)]

    if top and s["downloads"]:
        lines += ["", "<b>Что качают:</b>"]
        for cheat in top:
            if int(cheat.get("downloads", 0)) <= 0:
                continue
            lines.append(
                f"• {escape(cheat['name'])} — <b>{int(cheat['downloads'])}</b>"
            )
    elif top:
        lines += ["", "Скачиваний пока не было — нажми любой файл, и график оживёт."]
    else:
        lines += ["", "Файлов пока нет — добавь первый через «➕ Добавить файл»."]

    refresh = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Обновить график", callback_data="admin:stats")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:panel")],
        ]
    )
    caption = "\n".join(lines)
    chart_path = storage.data_dir / "downloads_chart.png"

    try:
        build_downloads_chart(
            storage.download_events(), chart_path, storage.cheats()
        )
    except Exception as exc:  # график не должен ломать статистику
        log.exception("Не удалось построить график: %s", exc)
        if cb.message:
            await cb.message.answer(caption, reply_markup=refresh)
        await cb.answer()
        return

    if cb.message:
        if cb.message.photo:
            try:
                # повторное нажатие обновляет график, а не плодит сообщения
                await cb.message.edit_media(
                    InputMediaPhoto(media=FSInputFile(chart_path), caption=caption),
                    reply_markup=refresh,
                )
                await cb.answer()
                return
            except TelegramBadRequest:
                pass
        await cb.message.answer_photo(
            FSInputFile(chart_path), caption=caption, reply_markup=refresh
        )
        try:
            await cb.message.delete()
        except TelegramBadRequest:
            pass
    await cb.answer()


# ---------------------------------------------------------------- рассылка

@router.callback_query(F.data == "admin:broadcast", NeedPerm("broadcast"))
async def broadcast_start(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Broadcast.text)
    if cb.message:
        await cb.message.edit_text(
            "Отправь текст рассылки по пользователям бота. /cancel — отмена.\n\n"
            "Рассылка по группам со 2-го аккаунта — через userbot (см. README)."
        )
    await cb.answer()


@router.message(Broadcast.text, F.text, NotCommand(), NeedPerm("broadcast"))
async def broadcast_send(
    message: Message,
    state: FSMContext,
    storage: JsonStorage,
    bot: Bot,
    config: Config,
    admins: AdminBook,
) -> None:
    text = message.html_text
    await state.clear()

    sent = failed = 0
    for user_id in storage.user_ids():
        try:
            await bot.send_message(user_id, text)
            sent += 1
        except (TelegramForbiddenError, TelegramBadRequest):
            failed += 1
        await asyncio.sleep(0.05)

    can = _can(message.from_user.id, admins, config, storage)
    await message.answer(
        f"📤 Отправлено: {sent}\n🚫 Не дошло: {failed}",
        reply_markup=admin_panel_keyboard(can),
    )
