"""Админы и права бота — один текстовый файл admins.txt.

Формат: одна запись на строку, роль=ID.
    owner=8579015165      # главный админ: только он выдаёт права
    admin=123456789       # полный доступ, кроме выдачи прав
    moder=987654321       # статистика и удаление файлов

Всё после # или | считается комментарием.
Главный админ может быть только один — первый owner= считается главным.
Файл перечитывается на лету: правишь admins.txt, права применяются сразу,
перезапуск бота не нужен.
"""

from dataclasses import dataclass
from pathlib import Path

ROLE_TITLES = {
    "owner": "👑 главный админ",
    "admin": "🛠 админ",
    "moder": "🧹 модератор",
}

ROLE_ORDER = {"owner": 0, "admin": 1, "moder": 2}

PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset({"panel", "add", "delete", "broadcast", "stats", "admins"}),
    "admin": frozenset({"panel", "add", "delete", "broadcast", "stats"}),
    "moder": frozenset({"panel", "delete", "stats"}),
}

TEMPLATE = """# ==========================================================
#  CrackArch — админы и права
# ==========================================================
#  Формат: роль=ID   (ID — число, узнать можно у @userinfobot
#  или командой /myid в этом боте)
#
#  owner  — главный админ. Такой может быть только один.
#           Только он выдаёт и отзывает права.
#  admin  — добавляет и удаляет файлы, делает рассылку,
#           смотрит статистику.
#  moder  — удаляет файлы и смотрит статистику, добавлять не может.
#
#  Всё после # или | — комментарий, на права не влияет.
#  Файл читается на лету: сохранил — права сразу применились.
# ==========================================================

# --- главный админ (только одна строка owner) ---
owner=

# --- админы ---
# admin=

# --- модераторы ---
# moder=
"""


@dataclass(frozen=True)
class Admin:
    user_id: int
    role: str
    note: str = ""

    @property
    def title(self) -> str:
        return ROLE_TITLES.get(self.role, self.role)


def _strip_comment(line: str) -> str:
    for marker in ("#", "|", "//"):
        if marker in line:
            line = line.split(marker, 1)[0]
    return line.strip()


def _note_part(line: str) -> str:
    for marker in ("#", "|", "//"):
        if marker in line:
            return line.split(marker, 1)[1].strip()
    return ""


class AdminBook:
    """Читает и пишет admins.txt, кэширует права по времени изменения файла."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._stamp: tuple[int, int] | None = None
        self._by_id: dict[int, Admin] = {}
        self._owner: int | None = None
        self.errors: list[str] = []
        self._ensure_file()
        self.reload(force=True)

    @property
    def path(self) -> Path:
        return self._path

    # --- файл ---

    def _ensure_file(self) -> None:
        if not self._path.exists():
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(TEMPLATE, "utf-8")

    def _stamp_now(self) -> tuple[int, int] | None:
        try:
            stat = self._path.stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    def reload(self, force: bool = False) -> bool:
        """Перечитывает файл, если он изменился. True — если данные обновились."""
        stamp = self._stamp_now()
        if stamp is None:
            return False
        if not force and stamp == self._stamp:
            return False

        by_id: dict[int, Admin] = {}
        owner: int | None = None
        errors: list[str] = []

        try:
            content = self._path.read_text("utf-8")
        except OSError as exc:
            self.errors = [f"не удалось прочитать файл: {exc}"]
            return False

        for number, raw in enumerate(content.splitlines(), 1):
            line = _strip_comment(raw)
            if not line:
                continue
            if "=" not in line:
                errors.append(f"строка {number}: нет знака «=», пропущено")
                continue

            role_raw, value = line.split("=", 1)
            role = role_raw.strip().lower()
            value = value.strip()
            if not value.isdigit():
                if value:
                    errors.append(f"строка {number}: «{value}» не похоже на ID")
                continue
            user_id = int(value)

            if role not in PERMISSIONS:
                errors.append(f"строка {number}: неизвестная роль «{role}»")
                continue

            note = _note_part(raw)
            if role == "owner":
                if owner is None:
                    owner = user_id
                else:
                    # второй owner не получает прав владельца
                    errors.append(
                        f"строка {number}: owner уже задан, "
                        f"{user_id} получил роль admin"
                    )
                    role = "admin"

            existing = by_id.get(user_id)
            if existing is not None and existing.role == role:
                continue
            by_id[user_id] = Admin(user_id, role, note)

        self._by_id = by_id
        self._owner = owner
        self.errors = errors
        self._stamp = stamp
        return True

    def _rewrite(self) -> None:
        header = TEMPLATE.split("# --- главный админ")[0]
        lines = [header.rstrip(), ""]
        lines.append("# --- главный админ (только одна строка owner) ---")
        lines.append(f"owner={self._owner}" if self._owner else "owner=")
        lines.append("")
        lines.append("# --- админы ---")

        admins = self.entries("admin")
        lines += [f"admin={a.user_id}" + (f" | {a.note}" if a.note else "") for a in admins]
        if not admins:
            lines.append("# admin=")
        lines.append("")
        lines.append("# --- модераторы ---")

        moders = self.entries("moder")
        lines += [f"moder={a.user_id}" + (f" | {a.note}" if a.note else "") for a in moders]
        if not moders:
            lines.append("# moder=")
        lines.append("")

        self._path.write_text("\n".join(lines), "utf-8")
        self.reload(force=True)

    # --- чтение ---

    @property
    def owner_id(self) -> int | None:
        self.reload()
        return self._owner

    def entries(self, role: str | None = None) -> list[Admin]:
        items = list(self._by_id.values())
        if role:
            items = [a for a in items if a.role == role]
        return sorted(items, key=lambda a: (ROLE_ORDER.get(a.role, 9), a.user_id))

    def role(self, user_id: int) -> str | None:
        self.reload()
        admin = self._by_id.get(user_id)
        return admin.role if admin else None

    def is_admin(self, user_id: int) -> bool:
        return self.role(user_id) is not None

    def can(self, user_id: int, permission: str) -> bool:
        role = self.role(user_id)
        return bool(role and permission in PERMISSIONS.get(role, ()))

    # --- запись ---

    def add(self, user_id: int, role: str = "admin", note: str = "") -> str:
        self.reload(force=True)
        role = role.lower().strip()
        if role not in PERMISSIONS:
            return f"Неизвестная роль «{role}». Доступны: admin, moder."
        if role == "owner":
            return "Главного админа меняют командой /setowner."
        if user_id == self._owner:
            return "Это главный админ — его роль меняется только через /setowner."

        self._by_id[user_id] = Admin(user_id, role, note.strip())
        self._rewrite()
        title = ROLE_TITLES.get(role, role)
        return f"{user_id} получил роль «{title}»."

    def remove(self, user_id: int) -> str:
        self.reload(force=True)
        if self._owner == user_id:
            return "Нельзя снять главного админа. Сначала /setowner на другого."
        if user_id not in self._by_id:
            return f"{user_id} в списке не было."
        self._by_id.pop(user_id, None)
        self._rewrite()
        return f"{user_id} убран из админов."

    def set_owner(self, user_id: int) -> str:
        self.reload(force=True)
        old = self._owner
        self._owner = user_id
        self._by_id[user_id] = Admin(user_id, "owner", "главный админ")
        if old and old != user_id:
            # прежний владелец остаётся админом, чтобы не потерять доступ
            self._by_id[old] = Admin(old, "admin", "бывший владелец")
        self._rewrite()
        return f"Главный админ теперь {user_id}."


def effective_role(
    user_id: int,
    book: AdminBook,
    owner_id: int | None = None,
    admin_ids: tuple[int, ...] = (),
) -> str | None:
    """Роль с учётом старых источников: owner_id в базе и ADMIN_IDS в .env."""
    role = book.role(user_id)
    if role:
        return role
    if owner_id is not None and owner_id == user_id:
        return "owner"
    if user_id in admin_ids:
        return "admin"
    return None


def permissions_of(
    user_id: int,
    book: AdminBook,
    owner_id: int | None = None,
    admin_ids: tuple[int, ...] = (),
) -> frozenset[str]:
    role = effective_role(user_id, book, owner_id, admin_ids)
    return PERMISSIONS.get(role or "", frozenset())
