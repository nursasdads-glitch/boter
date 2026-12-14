"""Категории и типы файлов.

Категория (edition):
    java     — Java Minecraft
    bedrock  — Bedrock Edition

Тип (что именно лежит внутри категории):
    cheats   — Читы
    packs    — Ресурспаки

Итоговая структура меню: категория → тип → файлы.
Roblox убран из проекта полностью: только Minecraft.
"""

CATEGORIES: dict[str, dict[str, str]] = {
    "java": {"title": "Java Minecraft", "emoji": "🟩"},
    "bedrock": {"title": "Bedrock Edition", "emoji": "🟦"},
}

KINDS: dict[str, dict[str, str]] = {
    "cheats": {"title": "Читы", "emoji": "🧪"},
    "packs": {"title": "Ресурспаки", "emoji": "🎨"},
}

DEFAULT_CATEGORY = "java"
DEFAULT_KIND = "cheats"


# ---------------------------------------------------------------- категории

def title(code: str) -> str:
    return CATEGORIES.get(code, CATEGORIES[DEFAULT_CATEGORY])["title"]


def emoji(code: str) -> str:
    return CATEGORIES.get(code, CATEGORIES[DEFAULT_CATEGORY])["emoji"]


def label(code: str) -> str:
    meta = CATEGORIES.get(code, CATEGORIES[DEFAULT_CATEGORY])
    return f"{meta['emoji']} {meta['title']}"


def normalize(code: str) -> str:
    """Неизвестная категория (например, старый roblox) → java."""
    return code if code in CATEGORIES else DEFAULT_CATEGORY


# ---------------------------------------------------------------- типы

def kind_title(code: str) -> str:
    return KINDS.get(code, KINDS[DEFAULT_KIND])["title"]


def kind_emoji(code: str) -> str:
    return KINDS.get(code, KINDS[DEFAULT_KIND])["emoji"]


def kind_label(code: str) -> str:
    meta = KINDS.get(code, KINDS[DEFAULT_KIND])
    return f"{meta['emoji']} {meta['title']}"


def normalize_kind(code: str) -> str:
    """Неизвестный/старый тип файла → читы."""
    return code if code in KINDS else DEFAULT_KIND


def full_label(category: str, kind: str) -> str:
    """Например: «🟩 Java Minecraft · 🧪 Читы»."""
    return f"{label(category)} · {kind_label(kind)}"
