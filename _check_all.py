import argparse
import asyncio
import shutil
from pathlib import Path

from PIL import Image

from admins import AdminBook, effective_role, permissions_of
from cats import CATEGORIES, KINDS, full_label
from chart import build_downloads_chart
from config import Config
from db import JsonStorage
from keyboards import (
    admin_type_keyboard,
    files_keyboard,
    gate_text,
    subscribe_keyboard,
    types_keyboard,
)
import userbot

BASE = Path(__file__).resolve().parent
TMP = BASE / "data" / "_test"
if TMP.exists():
    shutil.rmtree(TMP)
TMP.mkdir(parents=True)
TEST_CONFIG = Config(
    "token",
    "@test",
    "https://t.me/test",
    (),
    TMP / "cheats.json",
    None,
    0,
    "@partner",
    "https://t.me/partner",
)

# --- категории: только Java и Bedrock; типы: читы и ресурспаки ---
assert set(CATEGORIES) == {"java", "bedrock"}, CATEGORIES
assert set(KINDS) == {"cheats", "packs"}, KINDS
print("categories list: OK", sorted(CATEGORIES), "| kinds:", sorted(KINDS))

# --- хранилище и категории ---
storage = JsonStorage(TMP / "cheats.json")
storage.add_cheat("Delta Crack 1.21.4", "FILE1", 1, "java", "cheats")
storage.add_cheat("Meteor Client", "FILE2", 1, "java", "cheats")
storage.add_cheat("Bedrock Toolbox", "FILE3", 1, "bedrock", "cheats")
storage.add_cheat("Faithful 32x", "FILE4", 1, "java", "packs")
storage.add_cheat("Bedrock PvP Pack", "FILE5", 1, "bedrock", "packs")

assert len(storage.cheats()) == 5
assert len(storage.cheats("java")) == 3
assert len(storage.cheats("bedrock")) == 2
assert len(storage.cheats("java", "cheats")) == 2
assert len(storage.cheats("java", "packs")) == 1
assert storage.cheats("bedrock", "packs")[0]["name"] == "Bedrock PvP Pack"
assert storage.category_counts() == {"java": 3, "bedrock": 2}
assert storage.kind_counts() == {"cheats": 3, "packs": 2}
assert storage.kind_counts("java") == {"cheats": 2, "packs": 1}
print("categories: OK", storage.category_counts(), storage.kind_counts())

storage.log_download(1, 100)
storage.log_download(1, 101)
storage.log_download(3, 102)

assert storage.total_downloads() == 3
assert storage.top_cheats(1)[0]["downloads"] == 2
assert storage.stats()["kinds"] == {"cheats": 3, "packs": 2}
assert full_label("java", "packs") == "🟩 Java Minecraft · 🎨 Ресурспаки"
print("downloads: OK", storage.total_downloads())
print("labels: OK", full_label("bedrock", "cheats"))

# --- миграция старой категории roblox → java ---
legacy_path = TMP / "legacy.json"
legacy_path.write_text(
    '{"cheats": [{"id": 1, "name": "Old", "file_id": "F", "added_by": 1, '
    '"category": "roblox"}], "next_cheat_id": 2}',
    "utf-8",
)
legacy = JsonStorage(legacy_path)
assert legacy.cheats()[0]["category"] == "java"
assert legacy.cheats()[0]["kind"] == "cheats"
assert legacy.cheats("roblox") == []
assert legacy.cheats("java", "cheats")
print("legacy roblox migrated: OK")

# --- график с названиями ---
chart = build_downloads_chart(
    storage.download_events(), TMP / "chart.png", storage.cheats()
)
im = Image.open(chart).convert("RGB")
assert im.size == (1280, 680), im.size
panel = im.crop((830, 100, 1280, 600))
colors = panel.getcolors(maxcolors=500_000) or []
text_px = sum(c for c, (r, g, b) in colors if r > 150 and g > 150 and b > 150)
green_px = sum(c for c, (r, g, b) in colors if g > 150 and r < 120 and b < 170)
print(f"chart: OK {im.size}, panel text px={text_px}, green px={green_px}")
assert text_px > 500, "в панели не нарисовались названия"
assert green_px > 100, "в панели нет зелёных баров/цифр"

# --- тексты рассылки: Roblox выпилен ---
messages = userbot.load_messages()
print("messages:", len(messages))
for msg in messages:
    low = msg.lower()
    assert "minecraft" in low or "bedrock" in low, msg[:80]
    assert "roblox" not in low, msg[:80]
assert len(messages) >= 4

# --- парсинг групп ---
groups_file = TMP / "groups.txt"
groups_file.write_text(
    "# comment\n@one_group\nhttps://t.me/two_group\nt.me/three_group\n-1001234567890\n",
    "utf-8",
)
groups = userbot.load_groups(groups_file)
print("groups:", groups)
assert groups == ["@one_group", "two_group", "three_group", "-1001234567890"]

# --- dry-run рассылки ---
args = argparse.Namespace(
    dry_run=True, limit=2, only="", force=False, groups_file=str(groups_file)
)
code = asyncio.run(userbot.cmd_send(args))
assert code == 0

# --- автоответ ---
account = {
    "DM_REPLY": "Все там удачи 🤍\\n\\n🤖 Бот с читами: @gkdfhdfl_bot",
}
reply = (account.get("DM_REPLY") or userbot.DEFAULT_DM_REPLY).replace("\\n", "\n")
assert "🤍" in reply and "@gkdfhdfl_bot" in reply
print("dm reply:", reply.replace("\n", " | "))

# --- админы и права ---
book = AdminBook(TMP / "admins.txt")
assert book.owner_id is None
book.set_owner(999)
book.add(111, "admin", "друг")
book.add(222, "moder")

assert book.role(999) == "owner"
assert book.role(111) == "admin"
assert book.role(222) == "moder"
assert book.can(999, "admins")
assert not book.can(111, "admins")
assert book.can(111, "broadcast")
assert not book.can(222, "add")
assert book.can(222, "delete")
assert effective_role(111, book) == "admin"
assert permissions_of(222, book) >= {"panel", "delete", "stats"}
book.remove(111)
assert book.role(111) is None
assert "нельзя" in book.remove(999).lower()
print("admins: OK")

# второй owner в файле автоматически становится admin
second = TMP / "admins2.txt"
second.write_text("owner=1\nowner=2\nadmin=3\n", "utf-8")
book2 = AdminBook(second)
assert book2.owner_id == 1
assert book2.role(2) == "admin"
assert book2.role(3) == "admin"
assert any("owner уже задан" in e for e in book2.errors)
print("admins second owner: OK")

# перечитывание на лету
second.write_text("owner=1\nadmin=3\nmoder=4\n", "utf-8")
assert book2.role(4) == "moder"
print("admins hot reload: OK")

# --- клавиатуры меню и типов ---
types_markup = str(types_keyboard(TEST_CONFIG, "java", {"cheats": 2, "packs": 1}))
assert "kind:java:cheats" in types_markup
assert "kind:java:packs" in types_markup
files_markup = str(files_keyboard(TEST_CONFIG, storage.cheats("java", "packs"), "java", "packs"))
assert "kindback:java" in files_markup
admin_types = str(admin_type_keyboard("bedrock"))
assert "admintype:bedrock:cheats" in admin_types
assert "admintype:bedrock:packs" in admin_types
print("type keyboards: OK")

# --- подписка на 2 канала и кнопка «Наш канал» на партнёра ---
assert [ref.chat_id for ref in TEST_CONFIG.required_channels] == ["@test", "@partner"]
assert TEST_CONFIG.required_channel_ids == ("@test", "@partner")
assert TEST_CONFIG.promo_url == "https://t.me/partner"

sub_markup = str(subscribe_keyboard(TEST_CONFIG))
assert "https://t.me/test" in sub_markup
assert "https://t.me/partner" in sub_markup
assert "check_sub" in sub_markup

gate = gate_text(TEST_CONFIG)
assert "@test" in gate and "@partner" in gate

single = Config(
    "token", "@only", "https://t.me/only", (), TMP / "cheats.json", None, 0
)
assert len(single.required_channels) == 1
assert single.promo_url == "https://t.me/only"
assert "https://t.me/only" in str(subscribe_keyboard(single))
print("subscription gate (2 channels): OK")

# --- клавиатуры под роли ---
from keyboards import admin_panel_keyboard

owner_buttons = str(admin_panel_keyboard(permissions_of(1, book2)))
moder_buttons = str(admin_panel_keyboard(permissions_of(4, book2)))
assert "Админы" in owner_buttons
assert "Админы" not in moder_buttons
assert "Добавить файл" not in moder_buttons
assert "Список / удаление" in moder_buttons
print("keyboards by role: OK")

shutil.rmtree(TMP)
print("\nALL_CHECKS_OK")
