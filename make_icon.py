"""Генератор иконки CrackArch (512x512) в стиле биржевого графика."""

from pathlib import Path

from PIL import Image, ImageDraw

SS = 2  # суперсэмплинг для гладких краёв
SIZE = 512
S = SIZE * SS

BG_TOP = (18, 35, 30)
BG_BOTTOM = (8, 10, 13)
GREEN = (0, 224, 138)
GRID = (255, 255, 255, 12)

# ступенчатый график вверх (доли от размера холста)
PATH_NORM = [
    (0.15, 0.78),
    (0.34, 0.78),
    (0.34, 0.66),
    (0.53, 0.66),
    (0.53, 0.54),
    (0.72, 0.54),
    (0.72, 0.42),
    (0.855, 0.42),
    (0.855, 0.335),
]


def _lerp(a: int, b: int, t: float) -> int:
    return int(a + (b - a) * t)


def _gradient() -> Image.Image:
    img = Image.new("RGB", (S, S), BG_BOTTOM)
    d = ImageDraw.Draw(img)
    for y in range(S):
        t = (y / (S - 1)) ** 1.15
        color = tuple(_lerp(BG_TOP[i], BG_BOTTOM[i], t) for i in range(3))
        d.line([(0, y), (S, y)], fill=color)
    return img


def build_icon(out_path: Path) -> Path:
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=255
    )

    img = _gradient().convert("RGBA")
    img.putalpha(mask)

    # мягкое зелёное свечение у конца графика
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = int(S * PATH_NORM[-1][0]), int(S * PATH_NORM[-1][1])
    max_r = int(S * 0.40)
    for r in range(max_r, 0, -4):
        alpha = int(34 * (1 - r / max_r) ** 2)
        if alpha <= 0:
            continue
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=GREEN + (alpha,))
    img = Image.alpha_composite(img, glow)

    # сетка
    grid = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    step = S // 6
    for i in range(1, 6):
        gd.line([(i * step, 0), (i * step, S)], fill=GRID, width=SS)
        gd.line([(0, i * step), (S, i * step)], fill=GRID, width=SS)
    img = Image.alpha_composite(img, grid)

    pts = [(int(x * S), int(y * S)) for x, y in PATH_NORM]

    # заливка под графиком
    area = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ad = ImageDraw.Draw(area)
    ad.polygon(pts + [(pts[-1][0], int(S * 0.92)), (pts[0][0], int(S * 0.92))], fill=GREEN + (22,))
    img = Image.alpha_composite(img, area)

    # свечение линии
    line_glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(line_glow)
    width = int(S * 0.028)
    ld.line(pts, fill=GREEN + (30,), width=width * 3, joint="curve")
    ld.line(pts, fill=GREEN + (70,), width=int(width * 1.7), joint="curve")
    img = Image.alpha_composite(img, line_glow)

    # сама линия + кругляши в изломах
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.line(pts, fill=GREEN + (255,), width=width, joint="curve")
    for x, y in pts:
        ld.ellipse(
            [x - width // 2, y - width // 2, x + width // 2, y + width // 2],
            fill=GREEN + (255,),
        )
    img = Image.alpha_composite(img, layer)

    # финальная точка
    dot = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dot)
    lx, ly = pts[-1]
    r_outer = int(S * 0.042)
    r_inner = int(S * 0.024)
    dd.ellipse(
        [lx - r_outer, ly - r_outer, lx + r_outer, ly + r_outer],
        outline=GREEN + (255,),
        width=int(SS * 3),
    )
    dd.ellipse(
        [lx - r_inner, ly - r_inner, lx + r_inner, ly + r_inner],
        fill=(255, 255, 255, 255),
    )
    img = Image.alpha_composite(img, dot)

    # тонкая рамка
    border = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border)
    bd.rounded_rectangle(
        [SS, SS, S - SS - 1, S - SS - 1],
        radius=int(S * 0.22),
        outline=(0, 224, 138, 70),
        width=int(SS * 2),
    )
    img = Image.alpha_composite(img, border)

    final = img.resize((SIZE, SIZE), Image.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(out_path, "PNG", optimize=True)
    return out_path


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    out = build_icon(base / "data" / "icon.png")
    big = Image.open(out).resize((1024, 1024), Image.LANCZOS)
    big.save(base / "data" / "icon_1024.png")
    print("saved:", out)
