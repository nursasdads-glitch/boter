"""График скачиваний в стиле биржевого терминала (Pillow).

Слева — накопительный график, справа — топ файлов с названиями и счётчиками.
"""

import math
from datetime import datetime
from pathlib import Path

from cats import emoji as cat_emoji
from cats import kind_title
from cats import title as cat_title

BG = (11, 14, 17)
GRID = (34, 46, 56)
UP = (0, 224, 138)
TXT = (220, 230, 238)
MUTED = (122, 138, 149)

W, H = 1280, 680
PAD_L, PAD_R, PAD_T, PAD_B = 104, 56, 120, 120
PLOT_R = 800
PANEL_X = 846

_BOLD = (
    r"C:\Windows\Fonts\seguisb.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
_REG = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    for path in (_BOLD if bold else _REG) + _REG:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _fit(draw, text: str, font, max_width: float) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    trimmed = text
    while trimmed and draw.textlength(trimmed + "…", font=font) > max_width:
        trimmed = trimmed[:-1]
    return (trimmed + "…") if trimmed else "…"


def _nice_step(raw: float) -> float:
    if raw <= 1:
        return 1.0
    exp = math.floor(math.log10(raw))
    base = 10.0 ** exp
    for mult in (1, 2, 2.5, 5, 10):
        if raw <= mult * base:
            return mult * base
    return 10 * base


def _dash_h(draw, x0, x1, y, fill, dash=12, gap=9, width=1):
    x = x0
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=fill, width=width)
        x += dash + gap


def _dash_v(draw, x, y0, y1, fill, dash=12, gap=9, width=1):
    y = y0
    while y < y1:
        draw.line([(x, y), (x, min(y + dash, y1))], fill=fill, width=width)
        y += dash + gap


def _parse_points(events: list[dict]) -> list[tuple[float, int]]:
    points: list[tuple[float, int]] = []
    for index, event in enumerate(events, start=1):
        try:
            ts = datetime.fromisoformat(str(event["t"])).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        points.append((ts, index))
    return points


def _draw_ranking(draw, cheats: list[dict], top: int, bottom: int) -> None:
    draw.text((PANEL_X, top - 46), "ТОП ФАЙЛОВ", font=_font(20, True), fill=MUTED)

    if not cheats:
        draw.text(
            (PANEL_X, top + 10), "файлов пока нет", font=_font(21), fill=MUTED
        )
        return

    ranked = sorted(
        cheats, key=lambda c: int(c.get("downloads", 0)), reverse=True
    )[:7]
    max_count = max(int(c.get("downloads", 0)) for c in ranked) or 1

    row_h = (bottom - top) / 7
    name_font = _font(21)
    cat_font = _font(16)
    count_font = _font(23, True)
    bar_max = 286
    right = W - PAD_R

    for index, cheat in enumerate(ranked):
        y = top + index * row_h
        count = int(cheat.get("downloads", 0))

        name = _fit(draw, str(cheat["name"]), name_font, 236)
        draw.text((PANEL_X, y), name, font=name_font, fill=TXT)
        draw.text(
            (PANEL_X, y + 27),
            f"{cat_title(cheat.get('category', ''))} · "
            f"{kind_title(cheat.get('kind', ''))}",
            font=cat_font,
            fill=MUTED,
        )
        draw.text(
            (right, y + 2), str(count), font=count_font, fill=UP, anchor="ra"
        )

        bar_y = y + 50
        draw.rounded_rectangle(
            [PANEL_X, bar_y, PANEL_X + bar_max, bar_y + 6], radius=3, fill=GRID
        )
        filled = int(bar_max * (count / max_count))
        if filled > 0:
            draw.rounded_rectangle(
                [PANEL_X, bar_y, PANEL_X + filled, bar_y + 6], radius=3, fill=UP
            )


def build_downloads_chart(
    events: list[dict], out_path: Path, cheats: list[dict] | None = None
) -> Path:
    from PIL import Image, ImageDraw

    points = _parse_points(events)

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    x0, x1 = PAD_L, PLOT_R
    y0, y1 = PAD_T, H - PAD_B

    d.text((x0 - 24, 30), "CrackArch · скачивания", font=_font(36, True), fill=TXT)
    d.text((x0 - 24, 82), "накопительный график", font=_font(22), fill=MUTED)

    total = points[-1][1] if points else 0
    if points:
        d.text(
            (W - PAD_R, 40),
            f"всего: {total}",
            font=_font(30, True),
            fill=UP,
            anchor="ra",
        )

        max_v = total
        step = max(1, int(round(_nice_step(max_v / 4.0))))
        top_v = int(math.ceil(max_v * 1.08 / step) * step)

        def ypx(value: float) -> float:
            return y1 - (value / top_v) * (y1 - y0)

        value = 0
        while value <= top_v:
            yy = ypx(value)
            _dash_h(d, x0, x1, yy, GRID)
            d.text(
                (x0 - 16, yy), str(value), font=_font(22), fill=MUTED, anchor="rm"
            )
            value += step

        t0 = points[0][0]
        t1 = points[-1][0]
        if t1 - t0 < 600:
            mid = (t0 + t1) / 2
            t0, t1 = mid - 300.0, mid + 300.0
        span = t1 - t0

        def xpx(ts: float) -> float:
            return x0 + (ts - t0) / span * (x1 - x0)

        if span <= 3 * 3600:
            fmt = "%H:%M"
        elif span <= 48 * 3600:
            fmt = "%d.%m %H:%M"
        else:
            fmt = "%d.%m.%y"

        seen: list[tuple[float, str]] = []
        for i in range(5):
            ts = t0 + span * i / 4
            label = datetime.fromtimestamp(ts).strftime(fmt)
            px = xpx(ts)
            if seen and (label == seen[-1][1] or px - seen[-1][0] < 84):
                continue
            seen.append((px, label))
            _dash_v(d, px, y0, y1, GRID)
            d.text((px, y1 + 16), label, font=_font(21), fill=MUTED, anchor="ma")

        path: list[tuple[float, float]] = [(x0, ypx(0))]
        for ts, value in points:
            px = xpx(ts)
            path.append((px, path[-1][1]))
            path.append((px, ypx(value)))

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.polygon(path + [(path[-1][0], y1), (x0, y1)], fill=UP + (26,))
        od.line(path, fill=UP + (36,), width=12, joint="curve")
        od.line(path, fill=UP + (90,), width=6, joint="curve")
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        d = ImageDraw.Draw(img)
        d.line(path, fill=UP, width=3, joint="curve")

        lx, ly = path[-1]
        d.ellipse([lx - 10, ly - 10, lx + 10, ly + 10], outline=UP, width=2)
        d.ellipse([lx - 6, ly - 6, lx + 6, ly + 6], fill=(255, 255, 255))

        label = str(total)
        bold = _font(38, True)
        ty = ly - 16
        if ty < y0 + 30:
            d.text((lx, ly + 16), label, font=bold, fill=UP, anchor="mt")
        elif lx > x1 - 50:
            d.text((lx - 16, ty), label, font=bold, fill=UP, anchor="rs")
        else:
            d.text((lx, ty), label, font=bold, fill=UP, anchor="ms")
    else:
        d.text(
            (x0 + (x1 - x0) / 2, y0 + 180),
            "0 скачиваний",
            font=_font(44, True),
            fill=TXT,
            anchor="mm",
        )
        d.text(
            (x0 + (x1 - x0) / 2, y0 + 232),
            "график оживёт после первых скачиваний",
            font=_font(22),
            fill=MUTED,
            anchor="mm",
        )

    _draw_ranking(d, cheats or [], y0, y1)

    d.text(
        (W - PAD_R, H - 34),
        "CrackArch bot",
        font=_font(19),
        fill=(88, 102, 112),
        anchor="ra",
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG", optimize=True)
    return out_path
