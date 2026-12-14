"""Один процесс на всю работу юзербота: автоответ в ЛС + постинг в группы.

Почему так: у аккаунта один файл сессии Telegram, второй процесс его блокирует.
Поэтому автоответ и кампания живут в одном клиенте и работают одновременно.

Команды:
    python userbot_campaign.py run              # автоответ + поиск, вступление, посты
    python userbot_campaign.py run --dry-run    # только показать план
    python userbot_campaign.py watch            # только автоответ (висит всегда)
    python userbot_campaign.py cleanup          # выйти из каналов, куда вступил по ошибке

Состояние: data/campaign_state.json.

Если группа требует подписаться на канал, чтобы писать, юзербот выходит
из неё и ищет новую группу взамен (--replacements).
"""

import argparse
import asyncio
import json
import sys
import time
from datetime import date, datetime

from group_finder import (
    _account,
    _keywords,
    _label,
    _norm,
    find_groups,
    is_real_group,
)
from userbot import (
    BASE,
    GROUPS_FILE,
    SESSION_FILE,
    acquire_lock,
    get_int,
    load_account,
    load_groups,
    load_messages,
    log,
)

STATE_FILE = BASE / "data" / "campaign_state.json"
MAX_TEXT = 3800
DEFAULT_REPLY = (
    "Привет! Читы для Minecraft (Java и Bedrock) — в боте @gkdfhdfl_bot.\n"
    "Заходи, там всё бесплатно."
)

SUBSCRIBE_WORDS = ("подпис", "подписк", "subscribe", "subscription", "заявк")
CHANNEL_WORDS = ("канал", "каналы", "channel", "channels")

# ---------------------------------------------------------------- состояние

def load_state() -> dict:
    empty = {"joined": {}, "posted": {}, "daily": {}, "failed": {}, "left": {}}
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text("utf-8"))
            if isinstance(data, dict):
                for key, value in empty.items():
                    data.setdefault(key, value)
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return empty


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(STATE_FILE)


# ---------------------------------------------------------------- автоответ

def register_autoreply(client, account, me) -> None:
    """Автоответ в личку. Работает всё время, пока живёт процесс."""
    from telethon import events

    text = (account.get("DM_REPLY", "").strip() or DEFAULT_REPLY).replace("\\n", "\n")
    cooldown = get_int(account, "DM_COOLDOWN", 60)
    last: dict[int, float] = {}

    @client.on(events.NewMessage(incoming=True))
    async def handler(event):  # noqa: ANN001
        if not event.is_private or event.out:
            return
        sender = await event.get_sender()
        if sender is None or getattr(sender, "bot", False):
            return
        if sender.id == me.id:
            return

        now = time.monotonic()
        if now - last.get(sender.id, 0.0) < cooldown:
            return

        try:
            await client.send_message(sender.id, text)
        except Exception as exc:  # noqa: BLE001
            log(f"автоответ не ушёл {sender.id}: {type(exc).__name__}: {exc}")
            return

        last[sender.id] = now
        log(f"автоответ -> {sender.id}")

    log(f"автоответ включён, кулдаун {cooldown} c на человека")


# ---------------------------------------------------------------- текст

def build_post(template: str, cta: str) -> str:
    text = f"{template.strip()}\n\n{cta.strip()}"
    if len(text) > MAX_TEXT:
        text = text[: MAX_TEXT - 1] + "…"
    return text


def build_cta(me, override: str, channel: str) -> str:
    if override.strip():
        return override.strip().replace("\\n", "\n")
    handle = f"@{me.username}" if me.username else f"tg://user?id={me.id}"
    lines = [f"💬 Пиши в ЛС → {handle}"]
    if channel.strip():
        lines.append(f"📢 Канал: {channel.strip()}")
    return "\n".join(lines)


# ---------------------------------------------------------------- проверка типа

async def ensure_group(client, entity):
    """Возвращает сущность, только если это реальная группа, а не канал.

    Флаг megagroup есть у самой сущности Channel, а в ChannelFull его нет —
    поэтому проверять надо entity, иначе все группы отбраковываются.
    """
    if not is_real_group(entity):
        return None
    return entity


async def group_requires_subscription(client, entity) -> bool:
    """Эвристика: в группе просят подписаться на канал, чтобы писать.

    Смотрим описание группы, последние сообщения и подписи кнопок ботов.
    Telegram не отдаёт «причину запрета» напрямую, поэтому это именно
    эвристика: ищем слова о подписке вместе со словом «канал».
    """
    from telethon.tl.functions.channels import GetFullChannelRequest

    texts: list[str] = []
    try:
        full = await client(GetFullChannelRequest(channel=entity))
        about = getattr(getattr(full, "full_chat", None), "about", None)
        if about:
            texts.append(str(about))
    except Exception:  # noqa: BLE001
        pass

    try:
        history = await client.get_messages(entity, limit=50)
    except Exception:  # noqa: BLE001
        history = []

    for msg in history:
        if getattr(msg, "out", False):
            continue
        text = getattr(msg, "message", "") or ""
        if text:
            texts.append(text)
        markup = getattr(msg, "reply_markup", None)
        for row in getattr(markup, "rows", []) or []:
            for button in getattr(row, "buttons", []) or []:
                label = getattr(button, "text", "") or ""
                if label:
                    texts.append(str(label))

    blob = " ".join(texts).lower()
    asks_sub = any(word in blob for word in SUBSCRIBE_WORDS)
    mentions_channel = any(word in blob for word in CHANNEL_WORDS)
    return asks_sub and mentions_channel


async def leave_group(client, entity, key: str, state: dict, reason: str) -> bool:
    """Выходит из группы и запоминает её, чтобы больше не вступать."""
    from telethon.errors import FloodWaitError
    from telethon.tl.functions.channels import LeaveChannelRequest

    try:
        await client(LeaveChannelRequest(entity))
    except FloodWaitError as exc:
        wait = int(exc.seconds) + 5
        log(f"FloodWait {wait} c на выходе — жду")
        await asyncio.sleep(wait)
        try:
            await client(LeaveChannelRequest(entity))
        except Exception as exc2:  # noqa: BLE001
            log(f"выйти не удалось: {type(exc2).__name__}: {exc2}")
            return False
    except Exception as exc:  # noqa: BLE001
        log(f"выйти не удалось: {type(exc).__name__}: {exc}")
        return False

    state.setdefault("left", {})[key] = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "reason": reason,
    }
    state["joined"].pop(key, None)
    state["failed"].pop(key, None)
    save_state(state)
    log(f"вышел из группы ({reason})")
    return True


async def find_replacement(client, args, state: dict, exclude: set[str]):
    """Ищет новую группу взамен той, из которой вышли."""
    try:
        found = await find_groups(
            client,
            _keywords(args.keywords),
            args.per_keyword,
            args.min_members,
            args.search_delay,
        )
    except Exception as exc:  # noqa: BLE001
        log(f"поиск замены не удался — {type(exc).__name__}: {exc}")
        return None

    for key, row in sorted(
        found.items(), key=lambda item: item[1]["members"], reverse=True
    ):
        if key in exclude:
            continue
        if key in state["posted"] or key in state["failed"]:
            continue
        if key in state.get("left", {}):
            continue
        log(f"замена найдена: {_label(row)} ({row['members']} участников)")
        return row

    log("замена не найдена — подходящих новых групп нет")
    return None


# ---------------------------------------------------------------- кампания

async def run_campaign(client, args, me, state, messages) -> None:
    from telethon.errors import (
        ChannelPrivateError,
        ChatWriteForbiddenError,
        FloodWaitError,
        InviteRequestSentError,
        PeerFloodError,
        SlowModeWaitError,
        UserAlreadyParticipantError,
        UserBannedInChannelError,
    )
    from telethon.tl.functions.channels import JoinChannelRequest

    today = date.today().isoformat()
    posted_today = int(state["daily"].get(today, 0))
    cta = build_cta(me, args.cta, args.channel)

    # --- откуда берём группы ---
    if args.skip_search:
        targets = []
        for handle in load_groups(GROUPS_FILE):
            name = _norm(handle)
            targets.append({
                "key": name,
                "id": None,
                "username": name or None,
                "title": "",
                "members": 0,
                "joined": False,
                "join_request": False,
                "entity": None,
            })
        log(f"из data/groups.txt: {len(targets)}")
    else:
        found = await find_groups(
            client, _keywords(args.keywords), args.per_keyword,
            args.min_members, args.search_delay,
        )
        targets = sorted(found.values(), key=lambda r: r["members"], reverse=True)
        log(f"групп найдено: {len(targets)}")

    # --- фильтры ---
    if args.joined_only:
        targets = [t for t in targets if t.get("joined")]
        log(f"только уже присоединённые: {len(targets)}")

    # из групп, где требовали подписку, мы уже вышли — второй раз не лезем
    if not args.force:
        before = len(targets)
        targets = [t for t in targets if t["key"] not in state.get("left", {})]
        if before != len(targets):
            log(f"пропущено групп с обязательной подпиской: {before - len(targets)}")

    if not args.force:
        fresh = []
        for target in targets:
            if target["key"] in state["posted"]:
                continue
            if target["key"] in state["failed"] and not args.retry_failed:
                continue
            fresh.append(target)
        targets = fresh
        log(f"уже обработанные пропущены; к работе: {len(targets)}")

    if args.limit:
        targets = targets[: args.limit]

    if not targets:
        print("\nНечего делать: подходящих групп нет или все уже обработаны.")
        print("Подсказка: --force писать повторно, --retry-failed для упавших.")
        return

    print(
        f"\nПлан: {len(targets)} групп | пауза вход {args.join_delay} c, "
        f"пауза пост {args.post_delay} c | лимит в сутки {args.daily_limit} "
        f"(сегодня уже {posted_today})\n"
    )
    for index, target in enumerate(targets, 1):
        mark = "в группе" if target.get("joined") else "вступить"
        print(f"{index:>3}. {_label(target):<34}{mark:<12}{target['title'][:38]}")

    if args.dry_run:
        print("\n--- пример текста ---")
        print(build_post(messages[0], cta))
        print("\nDRY-RUN: ни вступлений, ни сообщений не было.")
        return

    joined = posted = failed = left = 0
    replacements_left = max(0, int(getattr(args, "replacements", 0)))
    seen_keys = {target["key"] for target in targets}

    for index, target in enumerate(targets, 1):
        if posted_today >= args.daily_limit:
            log(f"дневной лимит {args.daily_limit} достигнут — стоп")
            break

        key = target["key"]
        label = _label(target)
        prefix = f"[{index}/{len(targets)}] {label}"

        entity = target.get("entity")
        if entity is None:
            try:
                entity = await client.get_entity(target["username"] or target["id"])
            except (ChannelPrivateError, ValueError) as exc:
                log(f"{prefix}: недоступна — {type(exc).__name__}")
                state["failed"][key] = datetime.now().isoformat(timespec="seconds")
                failed += 1
                save_state(state)
                continue

        # жёсткая проверка: каналы не трогаем вообще
        checked = await ensure_group(client, entity)
        if checked is None:
            log(f"{prefix}: это канал, а не группа — пропуск (не подписываюсь)")
            state["failed"][key] = datetime.now().isoformat(timespec="seconds")
            failed += 1
            save_state(state)
            continue

        if not target.get("joined"):
            try:
                await client(JoinChannelRequest(entity))
                log(f"{prefix}: вступил в группу")
                state["joined"][key] = datetime.now().isoformat(timespec="seconds")
                save_state(state)
                joined += 1
                await asyncio.sleep(args.join_delay)
            except UserAlreadyParticipantError:
                log(f"{prefix}: уже участник")
            except InviteRequestSentError:
                log(f"{prefix}: группа по заявке, пост пропущен")
                state["failed"][key] = datetime.now().isoformat(timespec="seconds")
                failed += 1
                save_state(state)
                continue
            except FloodWaitError as exc:
                wait = int(exc.seconds) + 10
                log(f"{prefix}: FloodWait {wait} c на входе")
                await asyncio.sleep(wait)
                continue
            except Exception as exc:  # noqa: BLE001
                log(f"{prefix}: вход не удался — {type(exc).__name__}: {exc}")
                state["failed"][key] = datetime.now().isoformat(timespec="seconds")
                failed += 1
                save_state(state)
                continue

        text = build_post(messages[(index - 1) % len(messages)], cta)
        try:
            await client.send_message(entity, text, link_preview=False)
        except SlowModeWaitError as exc:
            wait = int(exc.seconds) + 5
            log(f"{prefix}: слоумод {wait} c — жду")
            await asyncio.sleep(min(wait, 300))
            try:
                await client.send_message(entity, text, link_preview=False)
            except Exception as exc2:  # noqa: BLE001
                log(f"{prefix}: после слоумода не ушло — {type(exc2).__name__}")
                state["failed"][key] = datetime.now().isoformat(timespec="seconds")
                failed += 1
                save_state(state)
                continue
        except (ChatWriteForbiddenError, UserBannedInChannelError) as exc:
            log(f"{prefix}: писать нельзя ({type(exc).__name__}) — проверяю причину")
            reason = (
                "banned"
                if isinstance(exc, UserBannedInChannelError)
                else "subscribe_required"
            )
            gated = (
                await group_requires_subscription(client, entity)
                if reason == "subscribe_required"
                else True
            )

            if gated:
                log(
                    f"{prefix}: "
                    + (
                        "группа требует подписку на канал — выхожу"
                        if reason == "subscribe_required"
                        else "бан в группе — выхожу"
                    )
                )
                if await leave_group(client, entity, key, state, reason):
                    left += 1

                if (
                    reason == "subscribe_required"
                    and not args.skip_search
                    and replacements_left > 0
                ):
                    replacement = await find_replacement(
                        client, args, state, seen_keys
                    )
                    if replacement is not None:
                        seen_keys.add(replacement["key"])
                        targets.append(replacement)
                        replacements_left -= 1
                        log(
                            f"в план добавлена замена: {_label(replacement)} "
                            f"(осталось замен: {replacements_left})"
                        )
                continue

            state["failed"][key] = datetime.now().isoformat(timespec="seconds")
            failed += 1
            save_state(state)
            continue
        except PeerFloodError:
            log("PeerFlood: Telegram ограничил отправку — стоп")
            print("\nАккаунт ограничен Telegram. Дай ему отдохнуть сутки-двое.")
            break
        except FloodWaitError as exc:
            wait = int(exc.seconds) + 10
            log(f"{prefix}: FloodWait {wait} c на посте")
            await asyncio.sleep(wait)
            continue
        except Exception as exc:  # noqa: BLE001
            log(f"{prefix}: пост не ушёл — {type(exc).__name__}: {exc}")
            state["failed"][key] = datetime.now().isoformat(timespec="seconds")
            failed += 1
            save_state(state)
            continue

        posted += 1
        posted_today += 1
        state["posted"][key] = datetime.now().isoformat(timespec="seconds")
        state["daily"][today] = posted_today
        state["failed"].pop(key, None)
        save_state(state)
        log(f"{prefix}: отправлено")

        if index < len(targets):
            await asyncio.sleep(args.post_delay)

    log(
        f"итог кампании: вступил {joined}, написал {posted}, "
        f"ошибок {failed}, вышел {left}"
    )
    print(
        f"\nКампания: вступил {joined}, написал {posted}, "
        f"ошибок {failed}, вышел {left}"
    )


# ---------------------------------------------------------------- команды

async def cmd_run(args: argparse.Namespace) -> int:
    from telethon import TelegramClient

    account = load_account()
    messages = load_messages()
    api_id, api_hash, phone = _account()

    state = load_state()
    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    log(f"запуск от @{me.username or me.id}")

    register_autoreply(client, account, me)

    try:
        await run_campaign(client, args, me, state, messages)

        if args.exit_after:
            return 0

        log("автоответ работает, кампания завершена. Ctrl+C — выход")
        print("\nАвтоответ работает. Это окно не закрывай — иначе ЛС останутся без ответа.")
        await client.run_until_disconnected()
        return 0
    finally:
        await client.disconnect()


async def cmd_watch(args: argparse.Namespace) -> int:
    from telethon import TelegramClient

    account = load_account()
    api_id, api_hash, phone = _account()

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    log(f"watch от @{me.username or me.id}")

    register_autoreply(client, account, me)
    print("Автоответ работает. Ctrl+C — выход.")

    try:
        await client.run_until_disconnected()
        return 0
    finally:
        await client.disconnect()


async def cmd_cleanup(args: argparse.Namespace) -> int:
    """Выходит из каналов, куда скрипт вступил по ошибке."""
    from telethon import TelegramClient
    from telethon.errors import FloodWaitError
    from telethon.tl.functions.channels import LeaveChannelRequest

    state = load_state()
    keys = list(state["joined"]) + list(state["failed"])
    if not keys:
        print("Чистить нечего.")
        return 0

    api_id, api_hash, phone = _account()
    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.start(phone=phone)

    left = kept = 0
    try:
        for key in keys:
            target = key if not key.startswith("id:") else int(key[3:])
            try:
                entity = await client.get_entity(target)
            except Exception:  # noqa: BLE001
                continue

            if getattr(entity, "broadcast", False) and not getattr(entity, "megagroup", False):
                if args.dry_run:
                    print(f"канал (вышел бы): @{getattr(entity, 'username', None) or entity.id}")
                    left += 1
                    continue
                try:
                    await client(LeaveChannelRequest(entity))
                    log(f"вышел из канала @{getattr(entity, 'username', None) or entity.id}")
                    left += 1
                except FloodWaitError as exc:
                    await asyncio.sleep(int(exc.seconds) + 5)
                except Exception as exc:  # noqa: BLE001
                    log(f"не вышел: {type(exc).__name__}")
                await asyncio.sleep(3)
            else:
                kept += 1

        print(f"\nКаналов покинуто: {left}. Групп оставлено: {kept}.")
        return 0
    finally:
        await client.disconnect()


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Юзербот: автоответ + кампания")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="автоответ + поиск, вступление, посты")
    run.add_argument("--keywords", default="", help="через запятую; по умолчанию Minecraft Java/Bedrock")
    run.add_argument("--per-keyword", type=int, default=30, help="результатов на слово (30)")
    run.add_argument("--min-members", type=int, default=100, help="минимум участников (100)")
    run.add_argument("--search-delay", type=int, default=4, help="пауза между поисками, сек")
    run.add_argument("--join-delay", type=int, default=20, help="пауза после вступления, сек")
    run.add_argument("--post-delay", type=int, default=45, help="пауза между постами, сек")
    run.add_argument("--daily-limit", type=int, default=25, help="постов в сутки (25)")
    run.add_argument("--limit", type=int, default=0, help="сколько групп за запуск")
    run.add_argument("--skip-search", action="store_true", help="брать список из data/groups.txt")
    run.add_argument("--joined-only", action="store_true", help="только где уже состоим")
    run.add_argument("--force", action="store_true", help="писать повторно")
    run.add_argument("--retry-failed", action="store_true", help="повторить упавшие")
    run.add_argument("--cta", default="", help="свой текст призыва")
    run.add_argument("--channel", default="@adapterigila", help="канал для подписи")
    run.add_argument("--dry-run", action="store_true", help="только показать план")
    run.add_argument(
        "--replacements",
        type=int,
        default=3,
        help="сколько новых групп искать взамен тех, где требуют подписку (3)",
    )
    run.add_argument("--exit-after", action="store_true", help="выйти после кампании")

    sub.add_parser("watch", help="только автоответ в ЛС")

    cleanup = sub.add_parser("cleanup", help="выйти из каналов, куда вступили по ошибке")
    cleanup.add_argument("--dry-run", action="store_true", help="только показать")

    return parser


def main() -> int:
    args = build_parser().parse_args()
    handlers = {"run": cmd_run, "watch": cmd_watch, "cleanup": cmd_cleanup}

    if not acquire_lock():
        print("Уже работает другой юзербот (автоответ или кампания).")
        print("Закрой его окно и запусти снова — сессия Telegram одна.")
        return 3

    try:
        return asyncio.run(handlers[args.command](args))
    except KeyboardInterrupt:
        print("\nОстановлено пользователем.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
