from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from admins import Admin
from cats import CATEGORIES, KINDS
from config import ChannelRef, Config

ADMIN_PANEL_USER_ID = 8579015165


def _as_channels(config_or_channels) -> list[ChannelRef]:
    """Принимает Config (старый код) или список/кортеж ChannelRef (новый)."""
    if isinstance(config_or_channels, Config):
        return list(config_or_channels.required_channels)
    return list(config_or_channels or [])


def subscribe_keyboard(config_or_channels) -> InlineKeyboardMarkup:
    """Кнопки подписки + проверка. Можно передать Config или список каналов."""
    channels = _as_channels(config_or_channels)
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=f"📢 {ref.title}", url=ref.url)]
        for ref in channels
    ]
    rows.append(
        [InlineKeyboardButton(text="✅ Проверить подписку", callback_data="check_sub")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def gate_text(config_or_channels) -> str:
    """Текст замка. Можно передать Config или список каналов."""
    channels = _as_channels(config_or_channels)
    if not channels:
        return (
            "🔓 <b>Подписка сейчас не требуется</b>\n\n"
            "Можно пользоваться ботом без подписки на каналы."
        )
    lines = "\n".join(f"• {ref.title}" for ref in channels)
    return (
        "🔒 <b>Доступ только для подписчиков</b>\n\n"
        "Подпишись на каналы:\n"
        f"{lines}\n\n"
        "Потом нажми «✅ Проверить подписку» — бот откроет все файлы."
    )


def categories_keyboard(
    config: Config,
    counts: dict[str, int],
    user_id: int | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for code, meta in CATEGORIES.items():
        count = counts.get(code, 0)
        suffix = f" · {count}" if count else ""
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{meta['emoji']} {meta['title']}{suffix}",
                    callback_data=f"cat:{code}",
                )
            ]
        )

    if user_id == ADMIN_PANEL_USER_ID:
        rows.append(
            [InlineKeyboardButton(text="🛠 Админ панель", callback_data="admin:panel")]
        )

    rows.append([InlineKeyboardButton(text="📣 Наш канал", url=config.promo_url)])
    if config.support_url:
        rows.append([InlineKeyboardButton(text="🆘 Поддержка", url=config.support_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def types_keyboard(
    config: Config, category: str, counts: dict[str, int]
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for code, meta in KINDS.items():
        count = counts.get(code, 0)
        suffix = f" · {count}" if count else ""
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{meta['emoji']} {meta['title']}{suffix}",
                    callback_data=f"kind:{category}:{code}",
                )
            ]
        )

    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="cat:back")])
    rows.append([InlineKeyboardButton(text="📣 Наш канал", url=config.promo_url)])
    if config.support_url:
        rows.append([InlineKeyboardButton(text="🆘 Поддержка", url=config.support_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def files_keyboard(
    config: Config, cheats: list[dict], category: str, kind: str
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for cheat in cheats:
        title = cheat["name"]
        if len(title) > 45:
            title = title[:44] + "…"
        downloads = int(cheat.get("downloads", 0))
        suffix = f" · ⬇️ {downloads}" if downloads else ""
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📦 {title}{suffix}",
                    callback_data=f"cheat:{cheat['id']}",
                )
            ]
        )

    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"kindback:{category}")]
    )
    rows.append([InlineKeyboardButton(text="📣 Наш канал", url=config.promo_url)])
    if config.support_url:
        rows.append([InlineKeyboardButton(text="🆘 Поддержка", url=config.support_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_panel_keyboard(can: frozenset[str] | set[str] | None = None) -> InlineKeyboardMarkup:
    if can is None:
        can = frozenset({"add", "delete", "broadcast", "stats", "admins"})

    rows: list[list[InlineKeyboardButton]] = []
    if "add" in can:
        rows.append([InlineKeyboardButton(text="➕ Добавить файл", callback_data="admin:add")])
    if "delete" in can:
        rows.append(
            [InlineKeyboardButton(text="📦 Список / удаление", callback_data="admin:list")]
        )
    if "admins" in can:
        rows.append([InlineKeyboardButton(text="👥 Админы", callback_data="admin:admins")])
    if "broadcast" in can:
        rows.append([InlineKeyboardButton(text="📢 Рассылка", callback_data="admin:broadcast")])
    if "stats" in can:
        rows.append([InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats")])
    if "add" in can or "admins" in can:
        rows.append(
            [InlineKeyboardButton(text="🔒 Подписки", callback_data="admin:subs")]
        )
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="cat:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def subscription_settings_keyboard(
    config: Config, flags: dict[str, bool]
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    labels = {"main": "Канал 1", "second": "Канал 2"}
    for ref in config.configured_channels:
        on = flags.get(ref.key, True)
        mark = "✅ ВКЛ" if on else "❌ ВЫКЛ"
        name = labels.get(ref.key, ref.key)
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{mark} · {name} {ref.title}",
                    callback_data=f"admin:sub:toggle:{ref.key}",
                )
            ]
        )
    if not config.configured_channels:
        rows.append(
            [InlineKeyboardButton(text="Нет каналов в .env", callback_data="admin:subs")]
        )
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def subscription_settings_text(config: Config, flags: dict[str, bool]) -> str:
    lines = [
        "🔒 <b>Обязательная подписка</b>",
        "",
        "Нажми на канал, чтобы включить или выключить требование подписки.",
        "Если все выключены — файлы доступны без подписки.",
        "",
    ]
    labels = {"main": "Канал 1", "second": "Канал 2"}
    for ref in config.configured_channels:
        on = flags.get(ref.key, True)
        mark = "✅ вкл" if on else "❌ выкл"
        name = labels.get(ref.key, ref.key)
        lines.append(f"• {name} <code>{ref.title}</code> — {mark}")
    if not config.configured_channels:
        lines.append("В .env не задано ни одного канала.")
    else:
        active = sum(1 for ref in config.configured_channels if flags.get(ref.key, True))
        lines.append("")
        lines.append(f"Сейчас требуется подписка на: <b>{active}</b> канал(ов).")
    lines.append("")
    lines.append(
        "Добавить/сменить канал 2: в <code>.env</code>\n"
        "<code>PARTNER_CHANNEL_ID=@username</code>\n"
        "<code>PARTNER_CHANNEL_URL=https://t.me/username</code>\n"
        "и перезапусти бота."
    )
    return "\n".join(lines)


def admin_type_keyboard(category: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{meta['emoji']} {meta['title']}",
                callback_data=f"admintype:{category}:{code}",
            )
        ]
        for code, meta in KINDS.items()
    ]
    rows.append([InlineKeyboardButton(text="✖️ Отмена", callback_data="admin:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_category_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{meta['emoji']} {meta['title']}",
                callback_data=f"admincat:{code}",
            )
        ]
        for code, meta in CATEGORIES.items()
    ]
    rows.append([InlineKeyboardButton(text="✖️ Отмена", callback_data="admin:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cheat_delete_keyboard(cheats: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"❌ {CATEGORIES.get(c.get('category', ''), {}).get('emoji', '📦')}"
                    f"{KINDS.get(c.get('kind', ''), {}).get('emoji', '')}"
                    f" #{c['id']} {c['name'][:30]}"
                ),
                callback_data=f"admin:del:{c['id']}",
            )
        ]
        for c in cheats
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admins_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить админа", callback_data="admin:adm:add")],
            [InlineKeyboardButton(text="➖ Удалить админа", callback_data="admin:adm:del")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:panel")],
        ]
    )


def admin_roles_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🛠 Админ", callback_data="admin:adm:role:admin")],
            [InlineKeyboardButton(text="🧹 Модератор", callback_data="admin:adm:role:moder")],
            [InlineKeyboardButton(text="✖️ Отмена", callback_data="admin:panel")],
        ]
    )


def admin_remove_keyboard(entries: list[Admin]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"❌ {a.title} · {a.user_id}",
                callback_data=f"admin:adm:rm:{a.user_id}",
            )
        ]
        for a in entries
        if a.role != "owner"
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:admins")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
