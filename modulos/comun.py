"""Lo que usan todos: rutas, ajustes de aspecto y archivos del programa."""
import os
import pwd
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    AQUI = Path(sys.executable).resolve().parent
    PROGRAMA = Path(sys.executable).resolve()
elif getattr(__loader__, "archive", None):  # KERMINAL.pyz
    PROGRAMA = Path(__loader__.archive).resolve()
    AQUI = PROGRAMA.parent
else:
    AQUI = Path(__file__).resolve().parent.parent
    PROGRAMA = AQUI / "kerminal.py"

BASE = AQUI / "comandos.db"
AJUSTES = AQUI / "ajustes.json"
PERFIL_IA = AQUI / "perfil-ia"  # las sesiones de las IA (ver ia.py)
SHELL = pwd.getpwuid(os.getuid()).pw_shell or "/bin/bash"
SHELLS = {Path(SHELL).name[:15], "fish", "bash", "zsh", "sh", "dash"}

MAX_HISTORIAL = 5000
MAX_ESTILOS = 256  # a partir de aquí se quitan los que ya no se usan: a Tk le pesan

FONDO = "#0c0a14"
SUPERFICIE = "#15111f"
SUPERFICIE2 = "#1d1729"
BORDE = "#2d2440"
TEXTO = "#f1edff"
GRIS = "#8f87a8"
ACENTO = "#8b3dff"
ACENTO_HOVER = "#a160ff"
ROJO = "#ff4d6d"
VERDE = "#06d6a0"
RED = "#4a2378"         # la red del fondo, sin luz
RED_NEON = "#e06cfa"    # la ola que la recorre
RED_CENTRO = "#f6c4ff"  # en lo más fuerte de la ola
FUENTE = "Noto Sans"
MONO = "Noto Sans Mono"
MONOS_ALTERNATIVAS = ("DejaVu Sans Mono", "Liberation Mono", "Ubuntu Mono",
                      "Hack", "JetBrains Mono", "Source Code Pro")
FONDO_TERMINAL = SUPERFICIE

COLORES_TERMINAL = {
    "black": "#3a3150", "red": ROJO, "green": VERDE, "brown": "#ffd166",
    "blue": "#5c9dff", "magenta": "#b77dff", "cyan": "#3dd6e0", "white": "#d9d3ec",
    "brightblack": "#6f6790", "brightred": "#ff7a92", "brightgreen": "#4ef0c4",
    "brightbrown": "#ffe08a", "brightblue": "#86b6ff", "brightmagenta": "#cfa3ff",
    "brightcyan": "#7ae9f0", "brightwhite": "#ffffff",
}

COLORES_BOTON = {
    "normal": (SUPERFICIE2, BORDE),
    "principal": (ACENTO, ACENTO_HOVER),
    "elegido": (BORDE, "#3a2f54"),
    "parar": (ROJO, "#ff6b85"),
    "apagado": (SUPERFICIE2, SUPERFICIE2),
}

COLORES_USO = {"fondo": "#000000", "texto": TEXTO, "gris": GRIS, "borde": BORDE, "acento": ACENTO,
               "claro": ACENTO_HOVER, "amarillo": "#ffd166", "rojo": ROJO}


def _recurso(nombre):
    if getattr(__loader__, "archive", None):
        return __loader__.get_data(nombre)
    return (Path(__file__).parent.parent / nombre).read_bytes()
