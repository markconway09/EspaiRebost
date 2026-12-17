"""La icona del programa (quadrat verd amb una «R», com la del navegador), dibuixada amb Pillow.

Es fa servir per a la icona del costat del rellotge i, en construir, per crear icona.ico.
"""

from PIL import Image, ImageDraw, ImageFont

VERD = (47, 107, 69, 255)  # #2f6b45, el color principal del programa


def dibuixa(mida=256, color=VERD) -> Image.Image:
    img = Image.new("RGBA", (mida, mida), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, mida - 1, mida - 1), radius=mida // 5, fill=color)
    try:
        lletra = ImageFont.truetype("arialbd.ttf", int(mida * 0.72))
    except OSError:
        lletra = ImageFont.load_default(size=int(mida * 0.72))
    d.text((mida / 2, mida / 2), "R", font=lletra, fill="white", anchor="mm")
    return img


def desa_ico(cami):
    dibuixa(256).save(cami, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
