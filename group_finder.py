"""Поиск групп по играм (Minecraft Java и Bedrock) для рассылки.

Глобальный поиск Telegram отдаёт почти только каналы, а писать в канале нельзя.
Поэтому для каждого найденного канала берётся его привязанный чат обсуждения
(linked chat) — это полноценная супергруппа, где участники могут писать.

Примеры:
    python group_finder.py search
    python group_finder.py search --keywords "minecraft читы, bedrock читы"
    python group_finder.py search --min-members 500 --limit 20
    python group_finder.py search --join --save

Без --join ничего не отправляет и не вступает — только показывает найденное.
Без --save не меняет data/groups.txt.
"""

import argparse
import asyncio
import sys

from userbot import GROUPS_FILE, SESSION_FILE, load_account, log, need_int

DEFAULT_KEYWORDS = (
    "читы майнкрафт, читы на майнкрафт, читы для майнкрафта, майнкрафт читы, "
    "читы пе майнкрафт, читы бедрок, читы bedrock, bedrock читы, читы на бедрок, "
    "minecraft читы, minecraft cheat, minecraft hacks, minecraft hack, "
    "minecraft client, minecraft читы пе, minecraft bedrock, "
    "minecraft bedrock hack, minecraft pe читы, кряк майнкрафт, "
    "читы майнкрафт пе, скачать читы майнкрафт, хакер майнкрафт"
)


# ---------------------------------------------------------------- утилиты

def _account() -> tuple[int, str, str | None]:
    acc = load_account()
    api_id = need_int(acc, "API_ID")
    api_hash = acc.get("API_HASH", "").strip()
    if not api_hash:
        raise SystemExit("В AccountLink.txt не заполнено поле API_HASH.")
    phone = acc.get("PHONE", "").strip() or None
    return api_id, api_hash, phone


def _norm(value: str) -> str:
    """Приводит @name, name и ссылку t.me/name к одному виду."""
    v = value.strip().rstrip("/").lower()
    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if v.startswith(prefix):
            v = v[len(prefix):]
            break
    return v.lstrip("@")


def _existing_groups() -> set[str]:
    if not GROUPS_FILE.exists():
        return set()
    found: set[str] = set()
    for raw in GROUPS_FILE.read_text("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        found.add(_norm(line))
    return found


def _keywords(raw: str) -> list[str]:
    source = raw.strip() or DEFAULT_KEYWORDS
    result = [part.strip() for part in source.split(",") if part.strip()]
    if not result:
        raise SystemExit("Список ключевых слов пуст.")
    return result


def _key_for(entity) -> str:
    username = getattr(entity, "username", None)
    return username.lower() if username else f"id:{entity.id}"


def _label(row: dict) -> str:
    return ("@" + row["username"]) if row["username"] else f"id:{row['id']}"


def is_real_group(entity) -> bool:
    """Настоящая группа/супергруппа, где могут писать участники. Канал — нет."""
    return bool(getattr(entity, "megagroup", False)) and not bool(
        getattr(entity, "broadcast", False)
    )


# ---------------------------------------------------------------- поиск

async def _linked_group(client, channel):
    """Возвращает привязанный чат обсуждения канала, если он есть."""
    from telethon.tl.functions.channels import GetFullChannelRequest

    try:
        full = await client(GetFullChannelRequest(channel=channel))
    except Exception:  # noqa: BLE001
        return None

    linked_id = getattr(full.full_chat, "linked_chat_id", None)
    if not linked_id:
        return None
    try:
        entity = await client.get_entity(linked_id)
    except Exception:  # noqa: BLE001
        return None
    return entity if is_real_group(entity) else None


async def find_groups(
    client,
    words: list[str],
    per_keyword: int = 30,
    min_members: int = 100,
    delay: float = 4.0,
    expand_linked: bool = True,
) -> dict[str, dict]:
    """Ищет чаты по словам. Возвращает {key: {entity, username, title, ...}}."""
    from telethon.errors import FloodWaitError
    from telethon.tl.functions.contacts import SearchRequest
    from telethon.tl.types import Channel

    found: dict[str, dict] = {}

    def remember(entity) -> bool:
        key = _key_for(entity)
        if key in found:
            return False
        members = int(getattr(entity, "participants_count", 0) or 0)
        found[key] = {
            "key": key,
            "id": entity.id,
            "username": getattr(entity, "username", None),
            "title": getattr(entity, "title", "") or key,
            "members": members,
            # left is False только когда мы точно состоим в чате
            "joined": getattr(entity, "left", None) is False,
            "is_group": True,
            "join_request": bool(getattr(entity, "join_request", False)),
            "entity": entity,
            "linked_from": None,
        }
        return True

    for word in words:
        try:
            response = await client(SearchRequest(q=word, limit=per_keyword))
        except FloodWaitError as exc:
            wait = int(exc.seconds) + 5
            log(f"FloodWait {wait} c на «{word}» — пауза")
            await asyncio.sleep(wait)
            try:
                response = await client(SearchRequest(q=word, limit=per_keyword))
            except Exception as exc2:  # noqa: BLE001
                log(f"«{word}»: поиск не удался — {type(exc2).__name__}: {exc2}")
                continue
        except Exception as exc:  # noqa: BLE001
            log(f"«{word}»: поиск не удался — {type(exc).__name__}: {exc}")
            continue

        groups = channels = skipped = 0
        for chat in getattr(response, "chats", []):
            if not isinstance(chat, Channel):
                continue
            members = int(chat.participants_count or 0)
            if members < min_members:
                continue

            # уже группа — берём как есть, каналы отбрасываем
            if is_real_group(chat):
                if remember(chat):
                    groups += 1
                continue

            channels += 1
            if not expand_linked:
                skipped += 1
                continue

            # это канал: пробуем его привязанный чат обсуждения
            linked = await _linked_group(client, chat)
            if linked is not None and remember(linked):
                found[_key_for(linked)]["linked_from"] = chat.title or chat.username
                groups += 1
            else:
                skipped += 1
            await asyncio.sleep(1.2)

        log(
            f"«{word}»: групп новых {groups} | каналов без чата пропущено {skipped} "
            f"| всего групп {len(found)}"
        )
        await asyncio.sleep(delay)

    return found


# ---------------------------------------------------------------- команды

async def cmd_search(args: argparse.Namespace) -> int:
    from telethon import TelegramClient

    words = _keywords(args.keywords)
    api_id, api_hash, phone = _account()

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    log(f"поиск от @{me.username or me.id}: слов {len(words)}")

    try:
        found = await find_groups(
            client, words, args.per_keyword, args.min_members, args.search_delay
        )

        if not found:
            print("\nНичего не найдено. Смени ключевые слова или снизь --min-members.")
            return 1

        rows = sorted(found.values(), key=lambda r: r["members"], reverse=True)
        if args.limit:
            rows = rows[: args.limit]

        _print_rows(rows)

        if args.join:
            await _join_all(client, rows, args)
        else:
            print("\nВступление не выполнялось (добавь --join).")

        if args.save:
            _save_groups(rows)
        else:
            print("data/groups.txt не изменялся (добавь --save).")

        return 0
    finally:
        await client.disconnect()


def _print_rows(rows: list[dict]) -> None:
    print(f"\nНайдено {len(rows)} чатов (по числу участников):\n")
    print(f"{'#':>3}  {'чат':34}{'участников':>13}  {'в чате':8}название")
    for index, row in enumerate(rows, 1):
        print(
            f"{index:>3}  {_label(row):34}{row['members']:>13,}  "
            f"{'да' if row['joined'] else 'нет':8}{row['title'][:38]}"
        )


async def _join_all(client, rows: list[dict], args: argparse.Namespace) -> None:
    from telethon.errors import (
        ChannelPrivateError,
        FloodWaitError,
        InviteRequestSentError,
        UserAlreadyParticipantError,
    )
    from telethon.tl.functions.channels import JoinChannelRequest

    targets = [row for row in rows if not row.get("joined")]
    if not targets:
        print("\nВо все найденные чаты уже вступили.")
        return

    print(f"\nВступаю: {len(targets)}, пауза {args.join_delay} c …")
    for index, row in enumerate(targets, 1):
        label = _label(row)
        try:
            await client(JoinChannelRequest(row["entity"]))
            row["joined"] = True
            log(f"[{index}/{len(targets)}] вступил: {label}")
        except UserAlreadyParticipantError:
            row["joined"] = True
            log(f"[{index}/{len(targets)}] уже участник: {label}")
        except InviteRequestSentError:
            log(f"[{index}/{len(targets)}] заявка отправлена: {label}")
        except ChannelPrivateError:
            log(f"[{index}/{len(targets)}] закрытый чат: {label}")
        except FloodWaitError as exc:
            wait = int(exc.seconds) + 5
            log(f"FloodWait {wait} c — пауза")
            await asyncio.sleep(wait)
        except Exception as exc:  # noqa: BLE001
            log(f"[{index}/{len(targets)}] не вступил {label}: {type(exc).__name__}: {exc}")
        await asyncio.sleep(args.join_delay)


def _save_groups(rows: list[dict]) -> None:
    existing = _existing_groups()
    fresh = [
        row
        for row in rows
        if row.get("joined") and row["username"]
        and row["username"].lower() not in existing
    ]
    if not fresh:
        print("В groups.txt нечего добавлять (или у чатов нет username).")
        return

    with GROUPS_FILE.open("a", encoding="utf-8") as fh:
        for row in fresh:
            fh.write(f"@{row['username']}\n")
    log(f"добавлено в data/groups.txt: {len(fresh)}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Поиск групп по играм для рассылки")
    sub = parser.add_subparsers(dest="command", required=True)

    search = sub.add_parser("search", help="найти группы/каналы по ключевым словам")
    search.add_argument("--keywords", default="", help="через запятую; по умолчанию Minecraft Java/Bedrock")
    search.add_argument("--per-keyword", type=int, default=30, help="результатов на слово (30)")
    search.add_argument("--limit", type=int, default=0, help="оставить N лучших по участникам")
    search.add_argument("--min-members", type=int, default=100, help="минимум участников (100)")
    search.add_argument("--search-delay", type=int, default=4, help="пауза между поисками, сек")
    search.add_argument("--join", action="store_true", help="вступить в найденные группы")
    search.add_argument("--join-delay", type=int, default=8, help="пауза между вступлениями, сек")
    search.add_argument("--save", action="store_true", help="дописать в data/groups.txt")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    handlers = {"search": cmd_search}
    try:
        return asyncio.run(handlers[args.command](args))
    except KeyboardInterrupt:
        print("\nОстановлено пользователем.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
