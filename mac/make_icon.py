from pathlib import Path
import sys

from PIL import Image, ImageDraw

SIZE = 1024
SUPERSAMPLE = 4
W = SIZE * SUPERSAMPLE

INK = (28, 32, 40, 255)
PAPER = (255, 255, 255, 255)
TEAL = (45, 178, 168, 255)


def build() -> Image.Image:
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W - 1, W - 1], radius=int(W * 0.225), fill=INK)
    left, right = int(W * 0.20), int(W * 0.80)
    top, bottom = int(W * 0.17), int(W * 0.83)
    fold = int(W * 0.16)
    d.polygon(
        [(left, top), (right - fold, top), (right, top + fold), (right, bottom), (left, bottom)],
        fill=PAPER,
    )
    d.polygon([(right - fold, top), (right, top + fold), (right - fold, top + fold)], fill=TEAL)
    stroke = int(W * 0.062)
    cx, cy = int(W * 0.36), int(W * 0.50)
    d.line(
        [(cx, cy - int(W * 0.10)), (cx + int(W * 0.11), cy), (cx, cy + int(W * 0.10))],
        fill=INK, width=stroke, joint="curve",
    )
    caret_y = cy + int(W * 0.065)
    d.rounded_rectangle(
        [int(W * 0.53), caret_y, int(W * 0.53) + int(W * 0.16), caret_y + stroke],
        radius=stroke // 2, fill=TEAL,
    )

    return img.resize((SIZE, SIZE), Image.LANCZOS)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "icon.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    build().save(out)
    print(f"wrote {out} ({SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
