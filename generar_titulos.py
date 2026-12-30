"""Genera titulos.png: los títulos en blanco con brillo de neón, sobre un cuadro negro y con
líneas de barrido (scanlines) solo dentro de él.

Cada fila es un título y cada columna, las líneas un píxel más abajo: al pasarlas seguidas,
bajan. Solo hace falta para cambiarlos (necesita Pillow). Uso: python generar_titulos.py
Lo que escribe al acabar es lo que va en TITULOS, en modulos/widgets.py.
"""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

AQUI = Path(__file__).resolve().parent
TITULOS = (("TERMINAL", 34, 50), ("COMANDOS", 34, 50), ("SUPERUSUARIO", 22, 36))  # letra y alto
AIRE = 12              # a los lados de las letras
PERIODO, GROSOR = 3, 1  # de una línea a la siguiente, y lo que mide cada una
OSCURO = 0.55          # el brillo que les queda a las letras en las líneas
CLARO = (0x1c, 0x12, 0x2e)  # las líneas en el cuadro: más oscuras que el negro no pueden ser
BRILLO = (("#7A1FFF", 22), ("#7A1FFF", 13), ("#B026FF", 6), ("#B026FF", 2))  # con letra de 185
GRANDE = 4             # se dibuja más grande y se reduce


def titulo(texto, letra, alto):
    fuente = ImageFont.truetype(str(AQUI / "fuentes" / "Tomorrow-SemiBold.ttf"), letra * GRANDE)
    x1, y1, x2, y2 = fuente.getbbox(texto)
    ancho = round((x2 - x1) / GRANDE) + 2 * AIRE
    tamano = ancho * GRANDE, alto * GRANDE
    letras = Image.new("L", tamano)
    ImageDraw.Draw(letras).text(((tamano[0] - x1 - x2) / 2, (tamano[1] - y1 - y2) / 2), texto,
                                font=fuente, fill=255)
    imagen = Image.new("RGB", tamano)
    for color, desenfoque in BRILLO:
        luz = letras.filter(ImageFilter.GaussianBlur(desenfoque * letra * GRANDE / 185))
        imagen.paste(color, mask=luz)
    imagen.paste("#FFFFFF", mask=letras)
    return imagen.resize((ancho, alto), Image.LANCZOS)


def rayar(imagen, fase):
    linea = ImageChops.lighter(imagen.point(lambda v: round(v * OSCURO)),
                               Image.new("RGB", imagen.size, CLARO))
    rayada = imagen.copy()
    for y in range(imagen.height):
        if (y - fase) % PERIODO < GROSOR:
            fila = (0, y, imagen.width, y + 1)
            rayada.paste(linea.crop(fila), fila)
    return rayada


def main():
    hechos = [(texto, titulo(texto, letra, alto)) for texto, letra, alto in TITULOS]
    hoja = Image.new("RGB", (max(i.width for _, i in hechos) * PERIODO, sum(i.height for _, i in hechos)))
    y = 0
    for texto, imagen in hechos:
        for fase in range(PERIODO):
            hoja.paste(rayar(imagen, fase), (fase * imagen.width, y))
        print(f'"{texto}": ({y}, {imagen.width}, {imagen.height}),')
        y += imagen.height
    hoja.save(AQUI / "titulos.png", optimize=True)


if __name__ == "__main__":
    main()
