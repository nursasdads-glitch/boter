import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cats import CATEGORIES, DEFAULT_CATEGORY, KINDS, DEFAULT_KIND

MAX_EVENTS = 5000  # сколько последних скачиваний держим для графика


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JsonStorage:
    """Хранилище на JSON: пользователи, файлы, категории, скачивания, владелец."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {
            "users": {},
            "cheats": [],
            "next_cheat_id": 1,
            "owner_id": None,
            "download_events": [],
            "subscription": {"main": True, "second": True},
        }
        self._load()

    # --- служебное ---

    def _load(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists():
            try:
                stored = json.loads(self._path.read_text("utf-8"))
            except (json.JSONDecodeError, OSError):
                return
            if isinstance(stored, dict):
                self._data.update(stored)
                self._data.setdefault("users", {})
                self._data.setdefault("cheats", [])
                self._data.setdefault("next_cheat_id", 1)
                self._data.setdefault("owner_id", None)
                self._data.setdefault("download_events", [])
                self._data.setdefault("subscription", {"main": True, "second": True})
        else:
            self._save()

        # миграция старых файлов: без категории/типа/счётчика,
        # а также удалённые категории (roblox) → java
        changed = False
        for cheat in self._data["cheats"]:
            if cheat.get("category") not in CATEGORIES:
                cheat["category"] = DEFAULT_CATEGORY
                changed = True
            if cheat.get("kind") not in KINDS:
                cheat["kind"] = DEFAULT_KIND
                changed = True
            if "downloads" not in cheat:
                cheat["downloads"] = 0
                changed = True
        if changed:
            self._save()

    def _save(self) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self._path)

    @property
    def data_dir(self) -> Path:
        return self._path.parent

    # --- пользователи ---

    def remember_user(self, user_id: int, username: str | None, full_name: str) -> None:
        with self._lock:
            self._data["users"][str(user_id)] = {
                "username": username,
                "full_name": full_name,
                "last_seen": _now(),
            }
            self._save()

    def user_ids(self) -> list[int]:
        return [int(uid) for uid in self._data["users"]]

    # --- владелец ---

    @property
    def owner_id(self) -> int | None:
        owner = self._data.get("owner_id")
        return int(owner) if owner else None

    def claim_owner(self, user_id: int) -> bool:
        with self._lock:
            if self._data.get("owner_id"):
                return False
            self._data["owner_id"] = user_id
            self._save()
            return True

    def is_admin(self, user_id: int, admin_ids: tuple[int, ...] = ()) -> bool:
        return user_id in admin_ids or self.owner_id == user_id

    # --- читы ---

    def add_cheat(
        self,
        name: str,
        file_id: str,
        added_by: int,
        category: str,
        kind: str = DEFAULT_KIND,
    ) -> dict:
        with self._lock:
            cheat = {
                "id": self._data["next_cheat_id"],
                "name": name,
                "file_id": file_id,
                "added_by": added_by,
                "category": category,
                "kind": kind,
                "created_at": _now(),
                "downloads": 0,
            }
            self._data["cheats"].append(cheat)
            self._data["next_cheat_id"] += 1
            self._save()
            return cheat

    def cheats(
        self, category: str | None = None, kind: str | None = None
    ) -> list[dict]:
        items = self._data["cheats"]
        if category:
            items = [c for c in items if c.get("category") == category]
        if kind:
            items = [c for c in items if c.get("kind", DEFAULT_KIND) == kind]
        return list(items)

    def category_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for cheat in self._data["cheats"]:
            code = cheat.get("category", DEFAULT_CATEGORY)
            counts[code] = counts.get(code, 0) + 1
        return counts

    def kind_counts(self, category: str | None = None) -> dict[str, int]:
        """Сколько файлов каждого типа (внутри категории или всего)."""
        counts: dict[str, int] = {}
        for cheat in self._data["cheats"]:
            if category and cheat.get("category") != category:
                continue
            code = cheat.get("kind", DEFAULT_KIND)
            counts[code] = counts.get(code, 0) + 1
        return counts

    def get_cheat(self, cheat_id: int) -> dict | None:
        return next((c for c in self._data["cheats"] if c["id"] == cheat_id), None)

    def remove_cheat(self, cheat_id: int) -> bool:
        with self._lock:
            before = len(self._data["cheats"])
            self._data["cheats"] = [
                c for c in self._data["cheats"] if c["id"] != cheat_id
            ]
            if len(self._data["cheats"]) == before:
                return False
            self._save()
            return True

    # --- скачивания ---

    def log_download(self, cheat_id: int, user_id: int) -> None:
        with self._lock:
            events = self._data.setdefault("download_events", [])
            events.append({"c": cheat_id, "u": user_id, "t": _now()})
            if len(events) > MAX_EVENTS:
                del events[: len(events) - MAX_EVENTS]

            for cheat in self._data["cheats"]:
                if cheat["id"] == cheat_id:
                    cheat["downloads"] = int(cheat.get("downloads", 0)) + 1
                    break
            self._save()

    def download_events(self) -> list[dict]:
        return list(self._data.get("download_events", []))

    # --- статистика ---

    def total_downloads(self) -> int:
        return sum(int(c.get("downloads", 0)) for c in self._data["cheats"])

    def top_cheats(self, limit: int = 10) -> list[dict]:
        return sorted(
            self._data["cheats"],
            key=lambda c: int(c.get("downloads", 0)),
            reverse=True,
        )[:limit]

    def stats(self) -> dict:
        return {
            "users": len(self._data["users"]),
            "cheats": len(self._data["cheats"]),
            "downloads": self.total_downloads(),
            "kinds": self.kind_counts(),
        }

    # --- обязательная подписка (вкл/выкл каналов) ---

    def subscription_flags(self) -> dict[str, bool]:
        raw = self._data.get("subscription") or {}
        return {
            "main": bool(raw.get("main", True)),
            "second": bool(raw.get("second", True)),
        }

    def set_subscription(self, key: str, enabled: bool) -> dict[str, bool]:
        if key not in ("main", "second"):
            raise ValueError(f"неизвестный слот подписки: {key}")
        with self._lock:
            flags = self.subscription_flags()
            flags[key] = bool(enabled)
            self._data["subscription"] = flags
            self._save()
            return dict(flags)

    def toggle_subscription(self, key: str) -> dict[str, bool]:
        flags = self.subscription_flags()
        return self.set_subscription(key, not flags.get(key, True))
