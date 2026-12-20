"""Gera os icones do Macro Mouse (assets/icon.ico e assets/icon.png).

Script de desenvolvimento: usa apenas Pillow e nao e necessario em tempo de execucao.
Execute a partir da raiz do projeto: python tools/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent.parent
ASSETS = BASE / "assets"
SIZE = 1024


def _diagonal_gradient(size, top_left, bottom_right):
    small = Image.new("RGB", (64, 64))
    pixels = small.load()
    for y in range(64):
        for x in range(64):
            t = (x + y) / 126.0
            pixels[x, y] = tuple(
                int(round(top_left[i] + (bottom_right[i] - top_left[i]) * t)) for i in range(3)
            )
    return small.resize((size, size), Image.Resampling.BICUBIC)


def build_icon():
    scale = 2  # supersampling para bordas suaves
    s = SIZE * scale

    def px(v):
        return int(round(v * scale))

    def box(x1, y1, x2, y2):
        return [px(x1), px(y1), px(x2), px(y2)]

    base = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Tile arredondado com gradiente roxo (combina com o logo da interface).
    tile_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle(box(34, 34, 990, 990), radius=px(222), fill=255)
    gradient = _diagonal_gradient(s, (152, 142, 255), (94, 77, 228)).convert("RGBA")
    base.paste(gradient, (0, 0), tile_mask)

    # Camada translucida para a borda interna e o preenchimento do mouse.
    overlay = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rounded_rectangle(box(48, 48, 976, 976), radius=px(208), outline=(255, 255, 255, 45), width=px(7))
    odraw.rounded_rectangle(box(346, 226, 678, 798), radius=px(166), fill=(255, 255, 255, 46))
    base = Image.alpha_composite(base, overlay)

    draw = ImageDraw.Draw(base)
    white = (255, 255, 255, 255)

    # Linha divisoria dos botoes e botao de rolagem (wheel).
    draw.rounded_rectangle(box(360, 436, 664, 488), radius=px(26), fill=white)
    draw.rounded_rectangle(box(487, 298, 537, 404), radius=px(25), fill=white)

    # Contorno do corpo por cima para acabamento.
    draw.rounded_rectangle(box(346, 226, 678, 798), radius=px(166), outline=white, width=px(54))

    # Ponto ciano (status online) no canto superior direito.
    draw.ellipse(box(722, 132, 894, 304), fill=(36, 30, 85, 255))
    draw.ellipse(box(746, 156, 870, 280), fill=(56, 189, 248, 255))

    icon = base.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    return icon


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = build_icon()

    png_path = ASSETS / "icon.png"
    icon.resize((512, 512), Image.Resampling.LANCZOS).save(png_path, format="PNG", optimize=True)

    ico_path = ASSETS / "icon.ico"
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon.save(ico_path, format="ICO", sizes=sizes)

    print(f"Icones gerados: {ico_path} e {png_path}")


if __name__ == "__main__":
    main()
