import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _parse_channel(raw: str) -> int | str:
    """Принимает @username, https://t.me/username или -100xxxxxxxxxx."""
    value = raw.strip().rstrip("/")
    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    if value.lstrip("-").isdigit():
        return int(value)
    return value if value.startswith("@") else f"@{value}"


def _make_url(chat_id: int | str, explicit: str = "") -> str:
    if explicit:
        if explicit.startswith(("http://", "https://")):
            return explicit
        return f"https://t.me/{explicit.lstrip('@').rstrip('/')}"
    if isinstance(chat_id, str):
        return f"https://t.me/{chat_id.lstrip('@')}"
    return "https://t.me"


@dataclass(frozen=True)
class ChannelRef:
    """Канал для обязательной подписки."""

    chat_id: int | str
    url: str
    key: str = "main"  # "main" | "second" — необязательный, для совместимости

    @property
    def title(self) -> str:
        tail = self.url.rstrip("/").rsplit("/", 1)[-1] or "канал"
        return tail if tail.startswith("@") else f"@{tail}"


@dataclass(frozen=True)
class Config:
    bot_token: str
    channel_id: int | str
    channel_url: str
    admin_ids: tuple[int, ...]
    data_path: Path
    support_url: str | None
    cooldown_seconds: int
    partner_channel_id: int | str | None = None
    partner_channel_url: str | None = None

    @property
    def configured_channels(self) -> tuple[ChannelRef, ...]:
        """Все каналы из .env (1 или 2)."""
        refs = [ChannelRef(self.channel_id, self.channel_url, "main")]
        if self.partner_channel_id and self.partner_channel_url:
            refs.append(
                ChannelRef(self.partner_channel_id, self.partner_channel_url, "second")
            )
        return tuple(refs)

    @property
    def required_channels(self) -> tuple[ChannelRef, ...]:
        """Совместимость со старым кодом: все сконфигурированные каналы.

        Реальную фильтрацию по вкл/выкл делает storage + active_required_channels().
        """
        return self.configured_channels

    def active_required_channels(
        self, flags: dict[str, bool] | None = None
    ) -> tuple[ChannelRef, ...]:
        """Только включённые для обязательной подписки."""
        if flags is None:
            return self.configured_channels
        return tuple(
            ref for ref in self.configured_channels if flags.get(ref.key, True)
        )

    @property
    def required_channel_ids(self) -> tuple[int | str, ...]:
        return tuple(ref.chat_id for ref in self.required_channels)

    def active_required_channel_ids(
        self, flags: dict[str, bool] | None = None
    ) -> tuple[int | str, ...]:
        return tuple(ref.chat_id for ref in self.active_required_channels(flags))

    @property
    def promo_url(self) -> str:
        return self.partner_channel_url or self.channel_url

    @classmethod
    def from_env(cls) -> "Config":
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise RuntimeError("BOT_TOKEN не задан в файле .env")

        raw_channel = os.getenv("CHANNEL_ID", "").strip()
        if not raw_channel:
            raise RuntimeError("CHANNEL_ID не задан в файле .env")
        channel_id = _parse_channel(raw_channel)

        channel_url = os.getenv("CHANNEL_URL", "").strip()
        channel_url = _make_url(channel_id, channel_url)

        admins_raw = os.getenv("ADMIN_IDS", "").replace(" ", "")
        admin_ids = tuple(int(x) for x in admins_raw.split(",") if x.isdigit())

        data_path = BASE_DIR / os.getenv("DATA_FILE", "data/cheats.json")
        support_url = os.getenv("SUPPORT_URL", "").strip() or None

        raw_cooldown = os.getenv("COOLDOWN_SECONDS", "10").strip()
        try:
            cooldown = max(0, int(raw_cooldown))
        except ValueError:
            cooldown = 10

        partner_raw = (
            os.getenv("PARTNER_CHANNEL_ID", "").strip()
            or os.getenv("CHANNEL2_ID", "").strip()
        )
        partner_url = (
            os.getenv("PARTNER_CHANNEL_URL", "").strip()
            or os.getenv("CHANNEL2_URL", "").strip()
        )
        partner_id = _parse_channel(partner_raw) if partner_raw else None
        if partner_id is None and partner_url:
            partner_id = _parse_channel(partner_url)
        partner_url = (
            _make_url(partner_id, partner_url) if partner_id is not None else None
        )

        return cls(
            bot_token=token,
            channel_id=channel_id,
            channel_url=channel_url,
            admin_ids=admin_ids,
            data_path=data_path,
            support_url=support_url,
            cooldown_seconds=cooldown,
            partner_channel_id=partner_id,
            partner_channel_url=partner_url,
        )
