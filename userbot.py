"""Userbot CrackArch: рассылка по игровым группам и автоответ в ЛС.

Команды:
    python userbot.py login        — вход в аккаунт (номер + код из Telegram)
    python userbot.py send         — рассылка по data/groups.txt
    python userbot.py send --dry-run — показать план без отправки
    python userbot.py autoreply    — автоответ всем, кто пишет в ЛС

Данные берутся из AccountLink.txt, тексты — из messages.txt.
"""

import argparse
import asyncio
import json
import random
import re
import socket
import sys
import time
from datetime import date, datetime
from pathlib import Path

# консоль Windows по умолчанию cp1251 — переводим вывод в UTF-8,
# иначе печать текстов с эмодзи падает с UnicodeEncodeError
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BASE = Path(__file__).resolve().parent
LINK_FILE = BASE / "AccountLink.txt"
MESSAGES_FILE = BASE / "messages.txt"
GROUPS_FILE = BASE / "data" / "groups.txt"
STATE_FILE = BASE / "data" / "broadcast_state.json"
LOG_FILE = BASE / "userbot.log"
SESSION_FILE = BASE / "data" / "crackarch_user"

DEFAULT_DM_REPLY = "Все там удачи 🤍\n\n🤖 Бот с читами: @gkdfhdfl_bot"
LOCK_PORT = 47833
_lock_socket: socket.socket | None = None


# ---------------------------------------------------------------- утилиты

def log(message: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} | {message}"
    print(line)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError as exc:
        # файл лога может держать другой процесс — из-за этого не падаем
        print(f"[log] не удалось записать в {LOG_FILE.name}: {exc}")


def acquire_lock(port: int = LOCK_PORT) -> bool:
    """Одна сессия Telegram — один процесс: автоответ, рассылка или кампания."""
    global _lock_socket
    if _lock_socket is not None:
        return True
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
        sock.listen(1)
    except OSError:
        sock.close()
        return False
    _lock_socket = sock
    return True


def load_account() -> dict[str, str]:
    if not LINK_FILE.exists():
        raise SystemExit("Нет файла AccountLink.txt — заполни api_id и api_hash.")

    data: dict[str, str] = {}
    for raw in LINK_FILE.read_text("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip().upper()] = value.strip()
    return data


def need_int(account: dict[str, str], key: str) -> int:
    raw = account.get(key, "").strip()
    if not raw.isdigit():
        raise SystemExit(
            f"В AccountLink.txt не заполнено поле {key}. "
            "Возьми его на https://my.telegram.org → API development tools."
        )
    return int(raw)


def get_int(account: dict[str, str], key: str, default: int) -> int:
    raw = account.get(key, "").strip()
    return int(raw) if raw.isdigit() else default


def load_messages() -> list[str]:
    if not MESSAGES_FILE.exists():
        raise SystemExit("Нет файла messages.txt с текстами рассылки.")
    blocks = re.split(
        r"^\s*---\s*$", MESSAGES_FILE.read_text("utf-8"), flags=re.MULTILINE
    )
    messages = []
    for block in blocks:
        lines = [
            line
            for line in block.splitlines()
            if not line.strip().startswith("#")
        ]
        text = "\n".join(lines).strip()
        if text:
            messages.append(text)
    if not messages:
        raise SystemExit("В messages.txt нет ни одного текста.")
    return messages


def load_groups(path: Path) -> list[str]:
    if not path.exists():
        return []
    groups: list[str] = []
    for raw in path.read_text("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if re.match(r"^(https?://)?t\.me/", line):
            line = re.sub(r"^(https?://)?t\.me/", "", line)
        line = line.rstrip("/")
        if line and line not in groups:
            groups.append(line)
    return groups


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text("utf-8"))
            if isinstance(data, dict):
                data.setdefault("sent", {})
                data.setdefault("daily", {})
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {"sent": {}, "daily": {}}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(STATE_FILE)


def as_entity(target: str):
    if re.fullmatch(r"-?\d+", target):
        return int(target)
    return target if target.startswith("@") else f"@{target}"


# ---------------------------------------------------------------- команды

async def cmd_login(args: argparse.Namespace) -> int:
    account = load_account()
    api_id = need_int(account, "API_ID")
    api_hash = account.get("API_HASH", "").strip()
    if not api_hash:
        raise SystemExit("В AccountLink.txt не заполнено поле API_HASH.")
    phone = account.get("PHONE", "").strip() or None

    from telethon import TelegramClient

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    log(f"вход выполнен: @{me.username or me.id} (id {me.id})")
    await client.disconnect()
    print("\nГотово. Сессия сохранена, теперь можно запускать рассылку.")
    return 0


async def cmd_whoami(args: argparse.Namespace) -> int:
    """Показывает, под кем работает сессия, и жива ли она вообще."""
    account = load_account()
    api_id = need_int(account, "API_ID")
    api_hash = account.get("API_HASH", "").strip()
    if not api_hash:
        raise SystemExit("В AccountLink.txt не заполнено поле API_HASH.")

    from telethon import TelegramClient

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            print("Сессия не авторизована: запусти userbot_login.bat и войди заново.")
            return 2
        me = await client.get_me()
        print(f"Сессия активна: @{me.username or '-'} (id {me.id})")
        print(f"Файл сессии: {SESSION_FILE}.session")
        return 0
    finally:
        await client.disconnect()


async def cmd_send(args: argparse.Namespace) -> int:
    account = load_account()
    messages = load_messages()
    groups = load_groups(Path(args.groups_file))
    if args.only:
        groups = [g for g in groups if g.lstrip("@").lower() == args.only.lstrip("@").lower()]

    if not groups:
        print("Список групп пуст: заполни data/groups.txt (по одной на строку).")
        return 1

    min_delay = get_int(account, "MIN_DELAY", 45)
    max_delay = max(min_delay, get_int(account, "MAX_DELAY", 120))
    daily_limit = get_int(account, "DAILY_LIMIT", 80)

    state = load_state()
    today = date.today().isoformat()
    sent_today = int(state["daily"].get(today, 0))

    queue = [
        g
        for g in groups
        if args.force or g not in state["sent"]
    ]

    print(f"Групп в списке: {len(groups)} | к отправке: {len(queue)}")
    print(f"Текстов: {len(messages)} | пауза {min_delay}-{max_delay} c | "
          f"лимит в сутки: {daily_limit} (уже {sent_today})")
    if args.limit:
        queue = queue[: args.limit]
    if args.dry_run:
        for index, group in enumerate(queue, start=1):
            text = messages[(index - 1) % len(messages)]
            print(f"\n--- {index}. {group} ---\n{text}")
        print("\nDRY-RUN: ничего не отправлено.")
        return 0

    from telethon import TelegramClient
    from telethon.errors import FloodWaitError

    api_id = need_int(account, "API_ID")
    api_hash = account.get("API_HASH", "").strip()
    if not api_hash:
        raise SystemExit("В AccountLink.txt не заполнено поле API_HASH.")
    phone = account.get("PHONE", "").strip() or None

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    log(f"аккаунт: @{me.username or me.id} (id {me.id})")

    sent = failed = 0
    try:
        for index, group in enumerate(queue, start=1):
            if sent_today >= daily_limit:
                log(f"дневной лимит {daily_limit} достигнут — стоп")
                break

            text = messages[(sent + failed) % len(messages)]
            try:
                await client.send_message(as_entity(group), text)
            except FloodWaitError as exc:
                wait = int(exc.seconds) + 5
                log(f"FloodWait {wait} c — пауза")
                await asyncio.sleep(wait)
                try:
                    await client.send_message(as_entity(group), text)
                except Exception as exc2:  # noqa: BLE001
                    log(f"{group}: ошибка после FloodWait — {type(exc2).__name__}: {exc2}")
                    failed += 1
                    continue
            except Exception as exc:  # noqa: BLE001
                log(f"{group}: не отправлено — {type(exc).__name__}: {exc}")
                failed += 1
                continue

            sent += 1
            sent_today += 1
            state["sent"][group] = datetime.now().isoformat(timespec="seconds")
            state["daily"][today] = sent_today
            save_state(state)
            log(f"[{index}/{len(queue)}] отправлено: {group}")

            if index < len(queue):
                delay = random.randint(min_delay, max_delay)
                log(f"пауза {delay} c")
                await asyncio.sleep(delay)
    finally:
        await client.disconnect()

    log(f"итог: отправлено {sent}, ошибок {failed}")
    return 0 if sent or not failed else 1


async def cmd_autoreply(args: argparse.Namespace) -> int:
    account = load_account()
    reply = account.get("DM_REPLY", "").strip() or DEFAULT_DM_REPLY
    reply = reply.replace("\\n", "\n")

    from telethon import TelegramClient, events

    api_id = need_int(account, "API_ID")
    api_hash = account.get("API_HASH", "").strip()
    if not api_hash:
        raise SystemExit("В AccountLink.txt не заполнено поле API_HASH.")
    phone = account.get("PHONE", "").strip() or None

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    log(f"автоответ запущен для @{me.username or me.id}. Ctrl+C — выход")

    last_reply: dict[int, float] = {}
    cooldown = get_int(account, "DM_COOLDOWN", 3600)

    @client.on(events.NewMessage(incoming=True))
    async def handler(event) -> None:  # noqa: ANN001
        if not event.is_private or event.out:
            return
        sender = await event.get_sender()
        if sender is None or getattr(sender, "bot", False):
            return
        if sender.id == me.id:
            return
        now = time.monotonic()
        if now - last_reply.get(sender.id, 0.0) < cooldown:
            return
        try:
            await client.send_message(sender.id, reply)
            last_reply[sender.id] = now
            log(f"автоответ -> {sender.id}")
        except Exception as exc:  # noqa: BLE001
            log(f"автоответ не ушёл ({sender.id}): {type(exc).__name__}: {exc}")

    await client.run_until_disconnected()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CrackArch userbot")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("login", help="войти в аккаунт и сохранить сессию")

    send = sub.add_parser("send", help="рассылка по группам")
    send.add_argument("--dry-run", action="store_true", help="только показать план")
    send.add_argument("--limit", type=int, default=0, help="сколько групп за этот запуск")
    send.add_argument("--only", default="", help="отправить только в одну группу")
    send.add_argument("--force", action="store_true", help="игнорировать историю отправок")
    send.add_argument(
        "--groups-file", default=str(GROUPS_FILE), help="свой файл со списком групп"
    )

    sub.add_parser("autoreply", help="автоответ в личные сообщения")
    sub.add_parser("whoami", help="проверить, какая сессия сохранена")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    handlers = {
        "login": cmd_login,
        "send": cmd_send,
        "autoreply": cmd_autoreply,
        "whoami": cmd_whoami,
    }
    if not acquire_lock():
        print("Уже работает другой юзербот (автоответ, рассылка или кампания).")
        print("Закрой его окно и запусти этот режим снова — сессия Telegram одна.")
        return 3
    try:
        return asyncio.run(handlers[args.command](args))
    except KeyboardInterrupt:
        print("\nОстановлено пользователем.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
