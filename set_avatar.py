"""Ставит аватарку бота из jpg/png.

Примеры:
    python set_avatar.py
    python set_avatar.py "C:\\path\\to\\photo.jpg"

Картинка обрезается по центру до квадрата, сжимается до 512x512
и отправляется в Telegram через setMyProfilePhoto.
"""

import argparse
import asyncio
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile, InputProfilePhotoStatic

from config import Config

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SOURCE = BASE_DIR / "data" / "avatar.jpg"
PREPARED = BASE_DIR / "data" / "avatar_512.jpg"


def prepare(src: Path, dst: Path = PREPARED) -> Path:
    """Квадрат по центру + 512x512 + JPEG (Telegram требует статичную аву)."""
    from PIL import Image

    image = Image.open(src).convert("RGB")
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    image = image.crop((left, top, left + side, top + side))
    image = image.resize((512, 512), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    image.save(dst, "JPEG", quality=95)
    return dst


async def main() -> int:
    parser = argparse.ArgumentParser(description="Сменить аватарку бота")
    parser.add_argument(
        "path",
        nargs="?",
        default="",
        help="путь к jpg/png (по умолчанию data/avatar.jpg)",
    )
    args = parser.parse_args()

    source = Path(args.path) if args.path.strip() else DEFAULT_SOURCE
    if not source.exists():
        print(f"FAIL: файл не найден: {source}")
        return 1

    prepared = prepare(source)
    config = Config.from_env()
    bot = Bot(token=config.bot_token)
    try:
        me = await bot.get_me()
        await bot.set_my_profile_photo(
            photo=InputProfilePhotoStatic(photo=FSInputFile(prepared))
        )
        print(f"OK: аватарка обновлена у @{me.username}")
        print(f"    подготовленный файл: {prepared}")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: {type(exc).__name__}: {exc}")
        print(
            "Если Telegram не даёт боту менять аву — сделай вручную:\n"
            "  @BotFather → /mybots → выбери бота → Edit Bot → Edit Botpic"
        )
        return 1
    finally:
        await bot.session.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
