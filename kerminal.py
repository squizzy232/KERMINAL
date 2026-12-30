"""KERMINAL: una terminal con tu lista de comandos al lado. Aquí solo se arranca; lo demás, en modulos/."""
import os
import shutil
import sqlite3
import sys
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import messagebox

try:
    import pyte  # noqa: F401
except ImportError:
    AQUI = Path(getattr(__loader__, "archive", __file__)).resolve().parent
    PYTHON_VENV = AQUI / ".venv" / "bin" / "python"
    if not getattr(sys, "frozen", False) and sys.prefix == sys.base_prefix and PYTHON_VENV.exists():
        os.execv(PYTHON_VENV, [str(PYTHON_VENV), "-B", str(AQUI / "kerminal.py"), *sys.argv[1:]])
    raise SystemExit("Falta pyte. En esta carpeta: python3 -m venv .venv && "
                     ".venv/bin/python -m pip install -r requirements.txt")

from modulos import comun  # noqa: E402
from modulos.acceso import poner_icono  # noqa: E402
from modulos.app import App  # noqa: E402
from modulos.comun import AQUI, BASE, MONOS_ALTERNATIVAS  # noqa: E402
from modulos.sesion import _entorno_terminal  # noqa: E402


def elegir_mono():
    """Devuelve una fuente monoespaciada instalada: Tk cambia en silencio a otra
    (a veces proporcional) si la pedida no existe, y eso rompe las columnas."""
    instaladas = {f.lower() for f in tkfont.families()}
    for familia in (comun.MONO, *MONOS_ALTERNATIVAS):
        if familia.lower() in instaladas and tkfont.Font(family=familia, size=10).metrics("fixed"):
            return familia
    return tkfont.nametofont("TkFixedFont").actual("family")


def main():
    raiz = tk.Tk(className="kerminal")
    comun.MONO = elegir_mono()
    try:
        poner_icono(raiz)
    except (OSError, tk.TclError) as error:
        print(f"No se pudo cargar Logo.png: {error}", file=sys.stderr)
    if not shutil.which("setsid", path=_entorno_terminal().get("PATH")):
        raiz.withdraw()
        messagebox.showerror("KERMINAL", "Falta setsid. Instala el paquete util-linux.")
        return
    if not os.access(AQUI, os.W_OK) or (BASE.exists() and not os.access(BASE, os.W_OK)):
        raiz.withdraw()
        messagebox.showerror("KERMINAL", f"No se puede escribir en {BASE}.\n"
                             "Mueve KERMINAL a una carpeta donde puedas guardar tus datos.")
        return
    try:
        app = App(raiz)
        if len(sys.argv) > 1:  # kerminal.py NOMBRE: abre y ejecuta ese comando de la lista
            app.ejecutar_al_abrir(sys.argv[1])
    except (sqlite3.Error, ValueError, KeyError, TypeError, OSError) as error:
        raiz.withdraw()
        messagebox.showerror("KERMINAL", f"No se pudo abrir {BASE}.\n\n{error}")
        return
    raiz.mainloop()


if __name__ == "__main__":
    main()
