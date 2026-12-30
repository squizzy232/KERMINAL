"""Genera las tiras de fuego a partir de un gif de llamas:

llamas.png: las bajas, que arden encima de los títulos.
llamas_abajo.png: las altas, las del borde de abajo de la ventana.

Cada fila es un fotograma; a la izquierda, normal, y a la derecha, en blanco (el fogonazo). Se
desvanecen hacia arriba. Solo hace falta para cambiarlas (necesita Pillow).
Uso: python generar_llamas.py LLAMAS.gif
Lo que escribe al acabar es lo que va en las clases Fuego y FuegoAbajo, en modulos/fondo.py.
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageSequence

# archivo, alto, ancho, qué parte de arriba se desvanece y brillo (rojo, verde y azul)
TIRAS = (("llamas.png", 24, 396, 0.6, (1, 1, 1)),
         ("llamas_abajo.png", 68, 560, 0.5, (0.76, 0.6, 0.92)))
FUNDIDO = 32  # lo que se mezclan los dos extremos, para repetir la tira sin que se note el corte


def sin_corte(tira, ancho):
    """Lo que sigue al final se funde con el principio: así, puesta otra al lado, continúa."""
    rampa = Image.new("L", (FUNDIDO, 1))
    rampa.putdata([round(255 * (x + 0.5) / FUNDIDO) for x in range(FUNDIDO)])
    unida = tira.crop((0, 0, ancho, tira.height))
    unida.paste(Image.composite(tira.crop((0, 0, FUNDIDO, tira.height)),
                                tira.crop((ancho, 0, ancho + FUNDIDO, tira.height)),
                                rampa.resize((FUNDIDO, tira.height))), (0, 0))
    return unida


def main():
    with Image.open(sys.argv[1]) as gif:
        pausa = gif.info.get("duration") or 100
        originales = [f.convert("RGBA") for f in ImageSequence.Iterator(gif)]
    for archivo, alto, ancho, desvanece, brillo in TIRAS:
        entero = round(originales[0].width * alto / originales[0].height)
        rampa = Image.new("L", (1, alto))
        rampa.putdata([round(255 * min(1, y / (alto * desvanece)) ** 1.5) for y in range(alto)])
        rampa = rampa.resize((ancho, alto))
        hoja = Image.new("RGBA", (ancho * 2, alto * len(originales)))
        for n, original in enumerate(originales):
            llamas = sin_corte(original.resize((entero, alto), Image.Resampling.LANCZOS), ancho)
            opaco = ImageChops.multiply(llamas.getchannel("A"), rampa)
            tabla = [round(v * parte) for parte in brillo for v in range(256)]
            llamas = llamas.convert("RGB").point(tabla).convert("RGBA")
            blanca = Image.new("RGB", llamas.size, "#FFFFFF").point(tabla).convert("RGBA")
            for i, imagen in enumerate((llamas, blanca)):
                imagen.putalpha(opaco)
                hoja.paste(imagen, (i * ancho, n * alto))
        hoja = hoja.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        hoja.save(Path(__file__).resolve().parent / archivo, optimize=True)
        print(f'ARCHIVO, ANCHO, ALTO = "{archivo}", {ancho}, {alto}  # {len(originales)} de {pausa} ms')


if __name__ == "__main__":
    main()
