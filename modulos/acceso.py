"""El acceso en el menú de aplicaciones y el icono."""
import os
import sys
import tkinter as tk
from pathlib import Path

from .comun import AQUI, PROGRAMA, _recurso
from .datos import _guardar_texto


def _ruta_acceso():
    datos = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not datos.is_absolute():
        datos = Path.home() / ".local/share"
    return datos / "applications" / "kerminal.desktop"


def _argumento_acceso(ruta):
    texto = str(ruta).replace("%", "%%")
    for signo in ('\\', '"', '$', '`'):
        texto = texto.replace(signo, '\\' + signo)
    return '"' + texto.replace('\\', '\\\\') + '"'


def instalar_acceso():
    destino = _ruta_acceso()
    if getattr(sys, "frozen", False):
        orden = [PROGRAMA]
    else:
        orden = [Path(sys.executable), "-B", PROGRAMA]
    empaquetado = getattr(sys, "frozen", False) or getattr(__loader__, "archive", None)
    icono = AQUI / ("kerminal.png" if empaquetado else "Logo.png")
    if any(c in str(ruta) for ruta in [*orden, icono] for c in "\r\n"):
        raise ValueError("La ruta de la aplicación contiene un salto de línea.")
    if not icono.exists():
        datos = _recurso("Logo.png")
        with icono.open("xb") as f:
            f.write(datos)

    plantilla = _recurso("kerminal.desktop").decode("utf-8")
    programa = " ".join(_argumento_acceso(arg) for arg in orden)
    entrada = plantilla.replace("Exec=kerminal\n", f"Exec={programa}\n")
    entrada = entrada.replace("Icon=kerminal\n", "Icon=" + str(icono).replace("\\", "\\\\") + "\n")
    _guardar_texto(destino, entrada)


def poner_icono(raiz):
    datos = _recurso("Logo.png")
    logo = tk.PhotoImage(master=raiz, data=datos, format="png")
    paso = (max(logo.width(), logo.height()) + 255) // 256
    raiz.iconphoto(True, logo.subsample(paso))
