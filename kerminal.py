import codecs
import collections
import copy
import ctypes
import fcntl
import json
import math
import os
import pwd
import queue
import random
import re
import secrets
import shutil
import sqlite3
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import messagebox

if getattr(sys, "frozen", False):
    AQUI = Path(sys.executable).resolve().parent
else:
    AQUI = Path(getattr(__loader__, "archive", __file__)).resolve().parent

try:
    import pyte
except ImportError:
    PYTHON_VENV = AQUI / ".venv" / "bin" / "python"
    if not getattr(sys, "frozen", False) and sys.prefix == sys.base_prefix and PYTHON_VENV.exists():
        os.execv(PYTHON_VENV, [str(PYTHON_VENV), "-B", str(AQUI / "kerminal.py"), *sys.argv[1:]])
    raise SystemExit("Falta pyte. En esta carpeta: python3 -m venv .venv && "
                     ".venv/bin/python -m pip install -r requirements.txt")

import uso  # noqa: E402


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


def mezclar(uno, otro, parte):
    """El color que hay entre los dos: parte 0 es uno y 1 es otro."""
    a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (uno, otro))
    return "#" + "".join(f"{round(x + (y - x) * parte):02x}" for x, y in zip(a, b))


def animar(widget, dura, paso, fin=None):
    """Llama a paso(de 0 a 1) durante esos milisegundos, frenando al llegar, y luego a fin().
    Devuelve una función que la corta donde esté."""
    empieza, viva, raiz = time.monotonic(), [True], widget._root()

    def tic():
        if not viva[0]:
            return
        try:
            if not widget.winfo_exists():
                return
            t = min(1, (time.monotonic() - empieza) * 1000 / dura)
            paso(1 - (1 - t) ** 3)
        except tk.TclError:
            return
        if t < 1:
            raiz.after(7, tic)
        elif fin:
            fin()
    tic()
    return lambda: viva.__setitem__(0, False)


def repintar(widget):
    for hijo in widget.winfo_children():
        if isinstance(hijo, (tk.Label, tk.Frame)):
            hijo.configure(bg=hijo.cget("bg"))
        repintar(hijo)


def aparecer(ventana):
    """Una ventana nueva, de transparente a opaca."""
    ventana.attributes("-alpha", 0)
    animar(ventana, 160, lambda p: ventana.attributes("-alpha", p))


class Boton(tk.Label):

    def __init__(self, padre, texto, comando, tipo="normal", **kw):
        super().__init__(padre, text=texto, fg=TEXTO, bg=COLORES_BOTON[tipo][0], cursor="hand2",
                         font=(FUENTE, 10, "normal" if tipo == "normal" else "bold"),
                         padx=kw.pop("padx", 14), pady=kw.pop("pady", 7), **kw)
        self.comando = comando
        self.tipo = tipo
        self.encima = self.pulsado = False
        self._color, self._parar = self.cget("bg"), None
        self._pintar(0)
        self.bind("<Enter>", lambda _e: self._raton(True))
        self.bind("<Leave>", lambda _e: self._raton(False))
        self.bind("<ButtonPress-1>", self._apretar)
        self.bind("<ButtonRelease-1>", self._soltar)

    def _raton(self, encima):
        self.encima = encima
        self._pintar()

    def _apretar(self, _e):
        self.pulsado = True
        self._pintar(60)

    def _soltar(self, e):
        self.pulsado = False
        self._pintar(220)
        dentro = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if dentro and self.tipo != "apagado":
            self.comando()

    def _pintar(self, dura=140):
        """Va del color que tenga ahora al que le toca."""
        apagado = self.tipo == "apagado"
        self.configure(fg=GRIS if apagado else TEXTO, cursor="arrow" if apagado else "hand2")
        desde, hasta = self._color, COLORES_BOTON[self.tipo][self.encima]
        if self.pulsado and not apagado:
            hasta = mezclar(hasta, "#ffffff", 0.22)
        if self._parar:
            self._parar()
            self._parar = None
        if not dura or desde == hasta:
            return self._poner(hasta)
        self._parar = animar(self, dura, lambda p: self._poner(mezclar(desde, hasta, p)))

    def _poner(self, color):
        self._color = color
        self.configure(bg=color)

    def cambiar(self, texto, tipo):
        if (texto, tipo) == (self.cget("text"), self.tipo):
            return
        self.tipo = tipo
        self.configure(text=texto)
        self._pintar()


def menu(padre):
    return tk.Menu(padre, tearoff=False, bg=SUPERFICIE, fg=TEXTO, bd=0,
                   activebackground=ACENTO, activeforeground=TEXTO,
                   font=(FUENTE, 10), relief="flat")


def etiqueta(padre, texto, **kw):
    return tk.Label(padre, text=texto, bg=kw.pop("bg", FONDO), fg=kw.pop("fg", GRIS),
                    font=kw.pop("font", (FUENTE, 10)), **kw)


# Dónde está cada uno en titulos.png: a qué altura, su ancho y su alto (ver generar_titulos.py)
TITULOS = {
    "TERMINAL": (0, 205, 50),
    "COMANDOS": (50, 225, 50),
    "SUPERUSUARIO": (100, 205, 36),
}


class Titulo(tk.Label):
    """Un título en blanco sobre un cuadro negro, con líneas de barrido que van bajando."""

    FASES = 3
    VELOCIDAD = 24  # píxeles por segundo que bajan
    hoja = None

    def __init__(self, padre, texto):
        super().__init__(padre, bg="#000000", bd=0, highlightthickness=0, padx=0, pady=0)
        y, ancho, alto = TITULOS[texto]
        try:
            if Titulo.hoja is None:
                Titulo.hoja = tk.PhotoImage(master=self._root(), data=_recurso("titulos.png"), format="png")
        except (OSError, tk.TclError) as error:
            print(f"No se pudo cargar titulos.png: {error}", file=sys.stderr)
            self.configure(text=texto, fg="#ffffff", font=(FUENTE, 15, "bold"), padx=10, pady=8)
            return
        self.fases = []
        for n in range(self.FASES):
            foto = tk.PhotoImage(master=self._root(), width=ancho, height=alto)
            self.tk.call(foto, "copy", self.hoja, "-from", n * ancho, y, (n + 1) * ancho, y + alto)
            self.fases.append(foto)
        self.configure(image=self.fases[0])
        self.puesta = 0
        padre.titulos.append(self)

    def bajar(self):
        """Lo llama la red en cada fotograma."""
        n = int(time.monotonic() * self.VELOCIDAD) % self.FASES
        if n != self.puesta:
            self.puesta = n
            self.configure(image=self.fases[n])


def recortar(texto, fuente, ancho):
    if fuente.measure(texto) <= ancho:
        return texto
    poco, mucho = 0, len(texto)
    while poco < mucho:
        medio = (poco + mucho + 1) // 2
        if fuente.measure(texto[:medio] + "…") <= ancho:
            poco = medio
        else:
            mucho = medio - 1
    return texto[:poco] + "…"


class Base:

    def __init__(self, archivo):
        if isinstance(archivo, Path):
            archivo.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not archivo.exists():
                archivo.touch(mode=0o600, exist_ok=True)
        self.con = sqlite3.connect(archivo)
        self.con.row_factory = sqlite3.Row
        with self.con:
            self.con.execute("""
                CREATE TABLE IF NOT EXISTS comandos (
                    id       INTEGER PRIMARY KEY,
                    nombre   TEXT NOT NULL,
                    comando  TEXT NOT NULL,
                    posicion INTEGER NOT NULL,
                    creado   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    cambiado TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )""")

    def lista(self):
        filas = self.con.execute("SELECT id, nombre, comando FROM comandos "
                                 "ORDER BY posicion, id")
        return [dict(f) for f in filas]

    def nuevo(self, nombre, comando):
        with self.con:
            cursor = self.con.execute(
                "INSERT INTO comandos (nombre, comando, posicion) VALUES "
                "(?, ?, (SELECT COALESCE(MAX(posicion), -1) + 1 FROM comandos))",
                (nombre, comando))
        return {"id": cursor.lastrowid, "nombre": nombre, "comando": comando}

    def cambiar(self, c):
        with self.con:
            self.con.execute("UPDATE comandos SET nombre = ?, comando = ?, "
                             "cambiado = datetime('now', 'localtime') WHERE id = ?",
                             (c["nombre"], c["comando"], c["id"]))

    def borrar(self, c):
        with self.con:
            self.con.execute("DELETE FROM comandos WHERE id = ?", (c["id"],))

    def ordenar(self, comandos):
        with self.con:
            self.con.executemany("UPDATE comandos SET posicion = ? WHERE id = ?",
                                 [(i, c["id"]) for i, c in enumerate(comandos)])

    def cerrar(self):
        self.con.close()


def cargar_ajustes():
    try:
        with open(AJUSTES, encoding="utf-8") as f:
            ajustes = json.load(f)
        return ajustes if isinstance(ajustes, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar_texto(destino, texto):
    destino.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, nombre = tempfile.mkstemp(dir=destino.parent, prefix=destino.stem + "-", suffix=".tmp")
    temporal = Path(nombre)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)


def guardar_ajustes(ajustes):
    _guardar_texto(AJUSTES, json.dumps(ajustes, ensure_ascii=False, indent=2))


def _entorno_terminal():
    entorno = os.environ.copy()
    if getattr(sys, "frozen", False):
        original = entorno.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            entorno.pop("LD_LIBRARY_PATH", None)
        else:
            entorno["LD_LIBRARY_PATH"] = original
        for clave in ("TCL_LIBRARY", "TK_LIBRARY"):
            entorno.pop(clave, None)
    activo = entorno.pop("VIRTUAL_ENV", None)
    entorno.pop("VIRTUAL_ENV_PROMPT", None)
    entorno.pop("_OLD_FISH_PROMPT_OVERRIDE", None)
    entorno.pop("_OLD_VIRTUAL_PATH", None)
    if "_OLD_VIRTUAL_PYTHONHOME" in entorno:
        entorno["PYTHONHOME"] = entorno.pop("_OLD_VIRTUAL_PYTHONHOME")

    excluir = {AQUI / ".venv" / "bin"}
    if activo:
        excluir.add(Path(activo) / "bin")
    if "PATH" in entorno:
        rutas = entorno["PATH"].split(os.pathsep)
        entorno["PATH"] = os.pathsep.join(r for r in rutas if Path(r) not in excluir)
    return entorno


CODIGO = re.compile(r"\x1b(?:\[(?P<csi>[0-?]*[ -/]*[@-~])"
                    r"|\](?P<osc>.*?)(?:\x07|\x1b\\)"
                    r"|[P_^X].*?(?:\x07|\x1b\\))", re.S)
CSI_A_MEDIAS = re.compile(r"\x1b\[[0-?]*[ -/]*")


def _sgr_sin_dos_puntos(cuerpo):
    partes = []
    for p in cuerpo.split(";"):
        if ":" not in p:
            partes.append(p)
            continue
        sub = p.split(":")
        if sub[0] in ("38", "48") and len(sub) > 2:
            if sub[1] == "2":
                rgb = [s for s in sub[2:] if s][-3:]
                if len(rgb) == 3:
                    partes += [sub[0], "2", *rgb]
            elif sub[1] == "5":
                partes += [sub[0], "5", sub[2]]
        elif sub[0] == "4":
            partes.append("24" if sub[1] in ("", "0") else "4")
    return ";".join(partes)


class Filtro:

    def __init__(self, contestar, al_acabar=lambda valor: None):
        """al_acabar(valor): la shell avisa de que un comando ha acabado (ver Aviso)."""
        self.contestar, self.al_acabar = contestar, al_acabar
        self.pendiente = ""

    def __call__(self, texto):
        texto = self.pendiente + texto
        self.pendiente = ""
        if "\x1b" not in texto:
            return texto
        trozos = []
        i = 0
        while (j := texto.find("\x1b", i)) >= 0:
            trozos.append(texto[i:j])
            m = CODIGO.match(texto, j)
            if m:
                trozos.append(self._arreglar(m))
                i = m.end()
                continue
            resto = texto[j:]
            if self._a_medias(resto):
                self.pendiente = resto
                return "".join(trozos)
            trozos.append("\x1b")
            i = j + 1
        trozos.append(texto[i:])
        return "".join(trozos)

    @staticmethod
    def _a_medias(resto):
        if len(resto) == 1:
            return True
        if len(resto) > 65536:
            return False
        if resto[1] == "[":
            return CSI_A_MEDIAS.fullmatch(resto) is not None
        return resto[1] in "]P_^X"

    def _arreglar(self, m):
        csi, osc = m.group("csi"), m.group("osc")
        if csi is not None:
            cuerpo, final = csi[:-1], csi[-1]
            if cuerpo[:1] in ("<", "=", ">") or re.search(r"[ -/]", cuerpo):
                return ""
            if cuerpo[:1] == "?":
                return m.group(0) if final in "hlJK" else ""
            if ":" in cuerpo:
                arreglado = _sgr_sin_dos_puntos(cuerpo) if final == "m" else ""
                return f"\x1b[{arreglado}m" if arreglado else ""
            return m.group(0)
        if osc is not None:
            codigo, _, valor = osc.partition(";")
            if codigo in ("10", "11") and valor == "?":
                color = TEXTO if codigo == "10" else FONDO_TERMINAL
                rgb = "/".join(color[k:k + 2] * 2 for k in (1, 3, 5))
                self.contestar(f"\x1b]{codigo};rgb:{rgb}\x1b\\")
                return ""
            if codigo == Aviso.CODIGO:
                self.al_acabar(valor)
                return ""
            return m.group(0) if codigo in ("0", "2") else ""
        return ""


class Pantalla(pyte.Screen):

    ALTERNATIVA = {47, 1047, 1049}
    RATON = {n << 5 for n in (1000, 1002, 1003)}  # el programa quiere enterarse del ratón (pyte los guarda así)
    RATON_SGR = 1006 << 5

    def __init__(self, columnas, filas, contestar):
        self.contestar = contestar
        self.subidas = []
        self.borrar_historial = False
        self._letras = {}  # estilo -> {letra: su celda}, para no hacerlas cada vez
        super().__init__(columnas, filas)

    def reset(self):
        self.principal = None
        super().reset()
        self.principal = None

    def write_process_input(self, data):
        self.contestar(data)

    def index(self):
        arriba, abajo = self.margins or (0, self.lines - 1)
        if self.cursor.y == abajo and arriba == 0 and self.principal is None:
            self.subidas.append(self.buffer[0])
        super().index()

    def draw(self, data):
        """Lo de siempre, letra corriente que cabe en la línea, de golpe; lo demás, como lo hace pyte."""
        c = self.cursor
        fin = c.x + len(data)
        if (fin > self.columns or not data.isascii() or not data.isprintable() or self.charset
                or self.g0_charset is not pyte.charsets.LAT1_MAP or pyte.modes.IRM in self.mode):
            super().draw(data)
            return
        letras = self._letras.get(c.attrs)
        if letras is None:
            if len(self._letras) >= 512:
                self._letras.clear()
            letras = self._letras[c.attrs] = {}
        linea = self.buffer[c.y]
        for x, letra in enumerate(data, c.x):
            celda = letras.get(letra)
            if celda is None:
                celda = letras[letra] = c.attrs._replace(data=letra)
            linea[x] = celda
        c.x = fin
        self.dirty.add(c.y)

    def rueda(self, abajo, x, y, pasos=3):
        """Lo que hay que mandarle al programa cuando se gira la rueda en esa celda, o None si lo que
        toca es mover el historial. A pantalla completa (less, vim…) no hay historial que mover."""
        if self.RATON & self.mode:
            boton = 65 if abajo else 64
            x, y = max(0, min(x, self.columns - 1)) + 1, max(0, min(y, self.lines - 1)) + 1
            if self.RATON_SGR in self.mode:
                return f"\x1b[<{boton};{x};{y}M"
            return "\x1b[M" + "".join(chr(32 + min(n, 94)) for n in (boton, x, y))
        if self.principal is not None:
            return (("\x1bO" if (1 << 5) in self.mode else "\x1b[") + "AB"[bool(abajo)]) * pasos
        return None

    def delete_lines(self, count=None):
        for y in range(self.lines):  # si falta alguna, pyte deja lo que había en vez de una vacía
            self.buffer[y]
        super().delete_lines(count)

    def erase_in_display(self, how=0, *args, **kwargs):
        if how == 3:
            self.borrar_historial = True
            self.subidas.clear()
        super().erase_in_display(how, *args, **kwargs)

    def set_mode(self, *modes, **kwargs):
        if kwargs.get("private") and self.ALTERNATIVA & set(modes) and self.principal is None:
            self.principal = (self.buffer, copy.copy(self.cursor))
            self.buffer = type(self.buffer)(self.buffer.default_factory)
            self.dirty.update(range(self.lines))
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes, **kwargs):
        if kwargs.get("private") and self.ALTERNATIVA & set(modes) and self.principal:
            self.buffer, self.cursor = self.principal
            self.principal = None
            self.cursor.x = min(self.cursor.x, self.columns - 1)
            self.cursor.y = min(self.cursor.y, self.lines - 1)
            self.dirty.update(range(self.lines))
        super().reset_mode(*modes, **kwargs)

    def resize(self, lines=None, columns=None):
        lines, columns = lines or self.lines, columns or self.columns
        if (lines, columns) == (self.lines, self.columns):
            return
        if lines < self.lines:
            sobran = self.lines - lines
            de_abajo = min(sobran, self.lines - 1 - self.cursor.y)
            de_arriba = sobran - de_abajo
            if self.principal is None:
                self.subidas.extend(self.buffer[y] for y in range(de_arriba))
            if de_arriba:
                for y in range(self.lines - de_arriba):
                    self.buffer[y] = self.buffer[y + de_arriba]
            for y in range(lines, self.lines):
                self.buffer.pop(y, None)
            self.cursor.y = max(0, self.cursor.y - de_arriba)
        if columns < self.columns:
            for linea in self.buffer.values():
                for x in range(columns, self.columns):
                    linea.pop(x, None)
        self.lines, self.columns = lines, columns
        self.cursor.x = min(self.cursor.x, columns - 1)
        self.cursor.y = min(self.cursor.y, lines - 1)
        self.set_margins()
        self.dirty.update(range(lines))


def _stat(pid):
    try:
        datos = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    campos = datos[datos.rindex(")") + 2:].split()
    return int(campos[1]), int(campos[2]), int(campos[5])


def _nombre(pid):
    try:
        return Path(f"/proc/{pid}/comm").read_text().strip()
    except OSError:
        return ""


def _es_root(pid):
    try:
        for linea in Path(f"/proc/{pid}/status").read_text().splitlines():
            if linea.startswith("Uid:"):
                return linea.split()[1] == "0"
    except OSError:
        pass
    return False


def _shell_root_debajo(pid):
    hijos = {}
    for nombre in os.listdir("/proc"):
        if nombre.isdigit() and (s := _stat(nombre)):
            hijos.setdefault(s[0], []).append(int(nombre))
    pendientes = list(hijos.get(pid, []))
    while pendientes:
        p = pendientes.pop()
        if _nombre(p) in SHELLS and _es_root(p):
            return p
        pendientes.extend(hijos.get(p, []))
    return None


def sin_adornos(texto, shell):
    """El comando sin lo que no se ejecuta (comillas, comentarios, heredocs), para mirar qué lleva.
    Lo que dentro de ellos sí se ejecuta, como $(...), se deja."""
    ejecuta = re.compile(r"\$\((?!\()|`" if shell != "fish" else r"\(")
    piezas = [r"\\\n", r"\\.", r"(?P<simple>\$?'(?:[^'\\]|\\.)*')" if shell == "fish" else r"(?P<simple>'[^']*')",
              r'(?P<doble>"(?:\\.|[^"\\])*")']
    if shell != "fish":
        piezas.append(r"(?<!<)<<-?(?!<)[ \t]*(?P<comilla>['\"]?)(?P<fin>\w+)(?P=comilla)(?P<resto>[^\n]*)"
                      r"\n(?P<cuerpo>(?:.*\n)*?)\t*(?P=fin)(?=\n|\Z)")
        piezas.append(r"\$\(\([^()]*\)\)")
    if shell != "zsh":  # en Zsh, al teclear, # no empieza un comentario
        piezas.append(r"(?:(?<=\s)|(?<![\s\S]))#[^\n]*")

    def cambia(m):
        trozo, grupos = m.group(0), m.groupdict()
        if trozo == "\\\n" or trozo.startswith("#"):
            return " "
        if grupos.get("doble") and ejecuta.search(trozo):
            return " _$( "
        if grupos.get("fin"):
            dentro = "" if grupos["comilla"] or not ejecuta.search(grupos["cuerpo"]) else " $( "
            return " _ " + sin_adornos(grupos["resto"], shell) + dentro
        return "_"
    return re.sub("|".join(piezas), cambia, texto)


class Prueba:
    """Un comando de la lista que se está ejecutando, para saber si ha fallado alguno de sus pasos.
    Ante la duda, no se da por bueno."""

    PIPE = re.compile(r"(?<![|>])\|(?!\|)")
    FONDO = re.compile(r"(?<![&<>|])&(?![&>])|&\|")
    NEGADO = re.compile(r"(?:^|[\s;(])!(?=\s)", re.M)
    BLOQUES_FISH = re.compile(r"(?:^|[;|&]|\b(?:and|or|not|command|builtin)\s)\s*(?:if|for|while|begin|switch|function|eval)\b"
                              r"|(?:^|\s)\{\s", re.M)

    SIN_CODIGO = re.compile(r"^\s*(?:set|function)\b|&\s*$")

    def __init__(self, texto, shell):
        self.shell, self.marcas = shell, []
        self.limpio = sin_adornos(texto, shell)
        self.varios = len([linea for linea in self.limpio.splitlines() if linea.strip()]) > 1
        self.con_trampa = shell in ("bash", "zsh") and (self.varios or ";" in self.limpio)
        self.antes = 0        # el código con que acabó lo anterior
        self.pasos = []       # en Fish, los que se mandan de uno en uno
        self.uno = 0          # 1 si es de varias líneas, pero un solo paso
        self.entero = True    # si no, puede faltar algún aviso

    def _escondido(self, texto):
        """Si algo de lo que lleva puede fallar sin que se note en su código ni en la trampa."""
        if re.search(r"[(`'\"]", texto) or self.FONDO.search(texto):
            return True
        tuberia = self.PIPE.search(texto)
        if self.shell == "fish":
            if ";" in texto or self.BLOQUES_FISH.search(texto):
                return True
            return bool(tuberia and re.search(r"&&|\|\||\n|\b(?:and|or)\b", texto))
        if re.search(r"\b(?:function|eval|coproc|trap)\b", texto):
            return True
        if self.con_trampa:  # no salta con lo de antes de && ni con !, y de las tuberías ve el final
            return bool(tuberia or "&&" in texto or self.NEGADO.search(texto))
        return bool(tuberia and re.search(r"&&|\|\|", texto))

    def resultado(self):
        """(cómo ha acabado, código): bien, mal (sin código si no se sabe cuál fue el primero),
        parado o duda."""
        codigos = [m[0] for m in self.marcas]
        if self.shell == "fish":  # algunas órdenes dejan el código que había, que no es suyo
            for texto, codigo in zip(self.pasos or [self.limpio], codigos):
                if not codigo or codigo != self.antes:
                    break
                if self.SIN_CODIGO.search(texto):
                    return "duda", None
        primero = next((m[3] for m in self.marcas if m[3]), 0)
        if 130 in codigos or primero == 130:
            return "parado", 130
        textos = self.pasos or [self.limpio]
        dudoso = (self.shell not in ("bash", "zsh", "fish") or not self.entero
                  or any(self._escondido(t) for t in textos)
                  or self.con_trampa and not all(m[2] for m in self.marcas)
                  or self.shell == "fish" and self.varios and len(self.marcas) != max(len(self.pasos), self.uno))
        if primero:
            return "mal", primero
        if any(codigos):
            return "mal", None if dudoso and (self.varios or ";" in self.limpio) else next(filter(None, codigos))
        if dudoso or any(len(m[1]) > 1 and any(m[1]) for m in self.marcas):  # algo de la tubería
            return "duda", None
        return "bien", 0


class Aviso:
    """Hace que la shell diga con qué código acaba cada comando, con una secuencia de escape que no
    se ve. Se le pide al abrirla, después de leer la configuración del usuario y sin tocarla.
    Solo en Bash, Zsh y Fish; dentro de otra shell (ssh, sudo -s...) no hay avisos.

    El aviso lleva el código, los de cada parte de la última tubería, si había trampa y el del primer
    fallo que ha visto. La trampa (ERR o ZERR) la pone la tecla TECLA, solo para lo siguiente que se
    ejecute y si el usuario no tiene la suya. En Fish no hay: los pasos se mandan de uno en uno, y la
    tecla guarda el comando entero en el historial."""

    CODIGO = "7717"
    TECLA = "\x1b[7717~"
    TECLA_FISH = "\x1b[24;8~"  # Ctrl+Alt+Mayús+F12: Fish solo atiende las que conoce
    MAX_PASOS = 60
    BASH = r"""[ -r ~/.bashrc ] && . ~/.bashrc
__kerminal_fallo() { (( ${#FUNCNAME[@]} > 1 )) || [[ -n $__kerminal_primero && $1 != 130 ]] || __kerminal_primero=$1; }
__kerminal_arma='if [[ -z $(trap -p ERR) ]]; then __kerminal_primero=; __kerminal_armado=1; trap "__kerminal_fallo \$?" ERR; fi'
__kerminal_fin() {
    local puesta=0
    [[ $3 == *__kerminal_fallo* ]] && puesta=1
    builtin printf '\e]%s;%s;%s;%s;%s\a' "$1" "$2" "$puesta" "$__kerminal_primero"
    __kerminal_armado= __kerminal_primero= __kerminal_codigo=$1
    return "$puesta"
}
__kerminal_igual() { return "$__kerminal_codigo"; }
__kerminal_orden='__kerminal_fin "$?" "${PIPESTATUS[*]}" "${__kerminal_armado:+$(trap -p ERR)}" || trap - ERR'
if (( BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] >= 501 )); then
    PROMPT_COMMAND=("$__kerminal_orden" "${PROMPT_COMMAND[@]}")
else
    PROMPT_COMMAND="$__kerminal_orden${PROMPT_COMMAND:+; __kerminal_igual; $PROMPT_COMMAND}"
fi
unset __kerminal_orden
for __kerminal_mapa in emacs-standard vi-insert; do
    bind -m "$__kerminal_mapa" -x '"\e[7717~": eval "$__kerminal_arma"' 2>/dev/null
done
unset __kerminal_mapa
"""
    ZSH = r"""if [[ -n ${KERMINAL_ZDOTDIR+x} ]]; then
    export ZDOTDIR=$KERMINAL_ZDOTDIR
    unset KERMINAL_ZDOTDIR
else
    unset ZDOTDIR
fi
__kerminal_fallo() { (( ${#funcstack} > 1 )) || [[ -n $__kerminal_primero && $1 != 130 ]] || __kerminal_primero=$1; }
__kerminal_arma() {
    [[ "$(trap)" == *ZERR* ]] || (( ${+functions[TRAPZERR]} )) && return
    typeset -g __kerminal_primero= __kerminal_armado=1
    trap '__kerminal_fallo $?' ZERR
}
__kerminal_fin() {
    local fin=$? tubos="$pipestatus" puesta=0
    if [[ -n $__kerminal_armado && "$(trap)" == *__kerminal_fallo* ]]; then
        puesta=1
        trap - ZERR
    fi
    builtin printf '\e]%s;%s;%s;%s;%s\a' "$fin" "$tubos" "$puesta" "$__kerminal_primero"
    typeset -g __kerminal_armado= __kerminal_primero=
    if (( ! ${+widgets[__kerminal_arma]} )); then
        zle -N __kerminal_arma
        bindkey -M emacs '\e[7717~' __kerminal_arma
        bindkey -M viins '\e[7717~' __kerminal_arma
    fi
    return $fin
}
typeset -ga precmd_functions
precmd_functions=(__kerminal_fin $precmd_functions)
[[ -r ${ZDOTDIR:-$HOME}/.zshenv ]] && . ${ZDOTDIR:-$HOME}/.zshenv
"""
    FISH = r"""function fish_greeting; functions -q saludo; and saludo; end
function __kerminal_fin --on-event fish_postexec
    set -l fin $status $pipestatus
    builtin printf '\e]%s;%s;%s;0;\a' $fin[1] "$fin[2..]"
end
function __kerminal_guarda
    test -r ARCHIVO; and history append -- (string collect < ARCHIVO)
    command rm -f ARCHIVO
end
set -l puede 0
test (string split . -- $version)[1] -ge 4; and not functions -q fish_should_add_to_history; and set puede 1
if test $puede = 1
    bind ctrl-alt-shift-f12 __kerminal_guarda
    bind -M insert ctrl-alt-shift-f12 __kerminal_guarda
end
builtin printf '\e]%s;0;;%s;\a' $puede
"""

    def __init__(self):
        self.testigo = secrets.token_hex(8)  # para que no lo pueda imitar lo que se ejecuta
        self.carpeta = self.shell = None
        self.por_pasos = False  # Fish, y se puede arreglar su historial

    def _texto(self, plantilla):
        return plantilla.replace("]%s;", f"]{self.CODIGO};{self.testigo};")

    def _archivo(self, nombre, texto):
        self.carpeta = tempfile.mkdtemp(prefix="kerminal-")
        archivo = Path(self.carpeta) / nombre
        archivo.write_text(texto, encoding="utf-8")
        return archivo

    def orden(self, shell, entorno):
        """Cómo abrir la shell. Puede cambiar el entorno."""
        self.ruta, self.shell = shell, Path(shell).name
        try:
            if self.shell == "fish":
                guion = self._archivo("inicio.fish", "")
                self.historial = guion.with_name("historial")
                guion.write_text(self._texto(self.FISH).replace("ARCHIVO", str(self.historial)), encoding="utf-8")
                return [shell, "-C", f"source {guion}"]
            if self.shell == "bash":
                return [shell, "--rcfile", str(self._archivo("bashrc", self._texto(self.BASH)))]
            if self.shell == "zsh":
                carpeta = self._archivo(".zshenv", self._texto(self.ZSH)).parent
                if "ZDOTDIR" in entorno:
                    entorno["KERMINAL_ZDOTDIR"] = entorno["ZDOTDIR"]
                entorno["ZDOTDIR"] = str(carpeta)
        except OSError:
            self.limpiar()
        return [shell]

    def leer(self, valor):
        """(código, los de la tubería, si había trampa, primer fallo), o None si no es de esta shell."""
        partes = valor.split(";")
        if len(partes) != 5 or partes[0] != self.testigo:
            return None
        try:
            return (int(partes[1]), [int(n) for n in partes[2].split()], partes[3] == "1", int(partes[4] or 0))
        except ValueError:
            return None

    def lista(self, marca):
        """Ha llegado el primer aviso: la shell ya ha leído lo suyo."""
        self.por_pasos = self.shell == "fish" and marca[2]
        if self.shell != "fish":
            self.limpiar()

    def pasos(self, comando):
        """En Fish, el comando partido en pasos que se pueden mandar sueltos, o None si no conviene."""
        lineas = comando.split("\n")
        if not self.por_pasos or len(lineas) > self.MAX_PASOS:
            return None
        pasos, paso = [], ""
        for i, linea in enumerate(lineas):
            paso += ("\n" if paso else "") + linea
            sigue = next((otra.strip() for otra in lineas[i + 1:] if otra.strip()), "")
            if re.match(r"(?:and|or)\b|&&|\|", sigue) or re.fullmatch(r"\s*(?:#.*)?", linea) and sigue:
                continue  # lo siguiente depende de esto, o esto es solo un comentario
            if not self.completo(paso):
                continue
            if paso.strip():
                pasos.append(paso)
            paso = ""
        # Las variables locales solo duran hasta que se ejecuta lo que se manda
        if paso.strip() or any(re.search(r"\b(?:set|read)\s(?:[^\n;|]*\s)?(?:-[a-zA-Z]*l|--local)", p)
                               and not re.match(r"\s*(?:function|begin|if|for|while|switch)\b", p) for p in pasos):
            return None
        return pasos

    def completo(self, texto):
        """Si la shell lo entiende. No lo ejecuta."""
        opciones = {"fish": ["-N", "-n", "/dev/stdin"], "zsh": ["-fn"]}.get(self.shell, ["-n"])
        entorno = {k: v for k, v in os.environ.items() if k != "BASH_ENV"}
        try:
            return subprocess.run([self.ruta, *opciones], input=texto.encode("utf-8", "replace"), env=entorno,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def limpiar(self):
        if self.carpeta:
            shutil.rmtree(self.carpeta, ignore_errors=True)
            self.carpeta = None


class Sesion:

    REPOSO = 0.3  # segundos sin más avisos para dar por acabado un comando de varias líneas
    PASO_CHATS = 40  # (ver abrir_conversaciones)

    def __init__(self, filas, columnas, al_atascar=lambda atascada: None):
        """al_atascar(sí o no): si queda algo por enviar, hay que llamar a vaciar() en cuanto la
        terminal admita más."""
        self.pantalla = Pantalla(columnas, filas, self.escribir)
        self.flujo = pyte.Stream(self.pantalla)
        self.leido = 0  # bytes de la última lectura
        self.filtro = Filtro(self.escribir, self._acabado)
        self.al_atascar, self.atascada = al_atascar, False
        self.cola = collections.deque()  # [bytes, cuántos se han enviado, si es un pegado entre corchetes]
        self.aviso, self.avisa = Aviso(), False  # avisa: ya ha llegado el primero, el de estar lista
        self.prueba, self.acabo = None, 0
        self.faltan = []  # los pasos que quedan por mandar (ver Aviso.pasos)
        self.ultimo = 0
        self.luego = None  # lo que toca hacer cuando la shell vuelva a estar lista
        self.decodificar = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.maestro = None
        self.proceso = None
        self.empezo = time.monotonic()
        self.ocupada = False
        self.pid_root = None
        self._mirado = None
        self._proxima_busqueda = 0
        self.entrando_hasta = 0

    def arrancar(self):
        maestro, esclavo = os.openpty()
        self.maestro = maestro
        self._poner_tamano()
        entorno = {k: v for k, v in _entorno_terminal().items()
                   if not k.startswith(("KONSOLE_", "VTE_", "TERM_PROGRAM", "KITTY_",
                                        "ALACRITTY_", "WT_", "TMUX", "COLUMNS", "LINES"))}
        entorno.update(TERM="xterm-256color", COLORTERM="truecolor", SHELL=SHELL)
        orden = ["setsid", "-c", *self.aviso.orden(SHELL, entorno)]
        self.esclavo = os.ttyname(esclavo)
        os.set_blocking(maestro, False)
        try:
            self.proceso = subprocess.Popen(orden, stdin=esclavo, stdout=esclavo,
                                            stderr=esclavo, cwd=Path.home(), env=entorno)
        except OSError:
            self.cerrar()
            raise
        finally:
            os.close(esclavo)

    def _poner_tamano(self):
        p = self.pantalla
        fcntl.ioctl(self.maestro, termios.TIOCSWINSZ, struct.pack("HHHH", p.lines, p.columns, 0, 0))

    def redimensionar(self, filas, columnas):
        self.pantalla.resize(filas, columnas)
        if self.maestro is not None:
            self._poner_tamano()

    def leer(self):
        try:
            datos = os.read(self.maestro, 65536)
        except BlockingIOError:
            return True
        except OSError:
            datos = b""
        if not datos:
            return False
        self.leido = len(datos)
        texto = self.filtro(self.decodificar.decode(datos))
        try:
            self.flujo.feed(texto)
        except Exception:
            pass
        if self.luego and (2004 << 5) in self.pantalla.mode:
            luego, self.luego = self.luego, None
            luego()
        return True

    def escribir(self, texto, pegado=False):
        """Lo pone en la cola y envía lo que la terminal admita ahora, sin esperar."""
        if self.maestro is None or not texto:
            return
        self.cola.append([texto.encode("utf-8", "replace"), 0, pegado])
        self.vaciar()

    def vaciar(self):
        while self.cola:
            turno = self.cola[0]
            datos, enviados, _ = turno
            try:
                turno[1] += os.write(self.maestro, datos[enviados:enviados + 65536])
            except BlockingIOError:
                break
            except OSError:
                self.cola.clear()
                break
            if turno[1] == len(datos):
                self.cola.popleft()
        if self.atascada != bool(self.cola):
            self.atascada = bool(self.cola)
            self.al_atascar(self.atascada)

    def pegar(self, texto):
        entre_corchetes = (2004 << 5) in self.pantalla.mode
        if entre_corchetes:
            while FIN_PEGADO in texto:  # si no, lo que venga detrás se tomaría por tecleado
                texto = texto.replace(FIN_PEGADO, "")
            texto = INICIO_PEGADO + texto + FIN_PEGADO
        self.escribir(texto, entre_corchetes)

    def ejecutar(self, comando, delante=""):
        self.escribir("\x05\x15" + delante)  # fuera del pegado, que Fish le quita los espacios
        if (2004 << 5) in self.pantalla.mode:
            self.pegar(comando)
        else:
            self.escribir(comando.replace("\n", "\r"))
        self.escribir("\r")

    def caja_claude(self):
        """Lo que hay escrito en el recuadro de Claude Code, o None si no está a la vista (porque
        pregunta algo, enseña una lista...)."""
        p = self.pantalla
        filas = ["".join(p.buffer[y][x].data for x in range(p.columns)).rstrip() for y in range(p.lines)]
        rayas = [y for y, fila in enumerate(filas) if fila.startswith("─" * 10)]
        for arriba, abajo in reversed(list(zip(rayas, rayas[1:]))):
            if abajo > arriba + 1 and filas[arriba + 1].startswith("❯"):
                dentro = [filas[arriba + 1][1:], *filas[arriba + 2:abajo]]
                return " ".join(fila.strip() for fila in dentro).strip()
        return None

    def abrir_conversaciones(self):
        """Abre /resume en Claude Code sin perder lo que haya a medias en su recuadro: Ctrl+S lo aparta
        y él mismo lo devuelve luego. Es un generador, y hay que seguirlo cada PASO_CHATS milisegundos.
        Solo pulsa Intro si en el recuadro pone justo /resume: si no, podría contestar a otra cosa."""
        for _ in range(2):
            if self.caja_claude() is None:
                return
            self.escribir("\x13")
            for _ in range(6):
                yield
            if self.caja_claude() is None:
                return
            self.escribir("/resume")
            for _ in range(25):
                yield
                if self.caja_claude() == "/resume":
                    self.escribir("\r")
                    return
            if self.caja_claude() is None:
                return
            # Con el recuadro vacío, Ctrl+S devuelve lo que se apartó antes: se quita /resume y otra vez
            self.escribir("\x7f" * len("/resume"))
            for _ in range(6):
                yield

    def parar(self):
        """Ctrl+C, por delante de lo que falte por enviar, que se descarta."""
        self.faltan = []
        if self.maestro is None:
            return
        try:
            con_senal = termios.tcgetattr(self.maestro)[3] & termios.ISIG
        except termios.error:
            con_senal = False
        resto = b""
        if self.cola and not con_senal:
            datos, enviados, pegado = self.cola[0]
            if enviados:  # sin dejar a medias una letra, una tecla ni un pegado
                corte = max(enviados, len(INICIO_PEGADO)) if pegado else enviados
                if len(datos) <= 16:
                    corte = len(datos)
                while corte < len(datos) and datos[corte] & 0xC0 == 0x80:
                    corte += 1
                resto = datos[enviados:corte]
                if pegado and corte < len(datos):
                    # Puede que ya se haya enviado parte del final
                    corte = max(corte, len(datos) - len(FIN_PEGADO))
                    resto += datos[corte:]
        self.cola.clear()
        if con_senal:
            # Con Ctrl+C se pierde lo que el programa no haya leído; pero, si está lleno, ni llegaría
            try:
                esclavo = os.open(self.esclavo, os.O_RDWR | os.O_NOCTTY)
                try:
                    termios.tcflush(esclavo, termios.TCIFLUSH)
                finally:
                    os.close(esclavo)
            except (OSError, termios.error):
                pass
        if resto:
            self.cola.append([resto, 0, False])
        self.escribir("\x03")

    # ---------- Cómo acaban los comandos de la lista ----------
    def ejecutar_y_mirar(self, comando):
        """Como ejecutar, pero luego recoger() dice cómo ha acabado."""
        self.prueba, self.acabo = None, 0
        # Con otra shell delante (superusuario) el aviso que llegase sería el de haber salido de ella
        if not self.avisa or self.pid_root is not None or self.estado_root() != "no":
            return self.ejecutar(comando)
        prueba = self.prueba = Prueba(comando, self.aviso.shell)
        if prueba.shell == "fish" and prueba.varios:
            pasos = self.aviso.pasos(comando)
            if pasos and len(pasos) > 1:
                prueba.pasos = [sin_adornos(p, "fish") for p in pasos]
                self.entera, self.faltan = comando, pasos
                return self._siguiente()
            prueba.uno = int(bool(pasos))
        elif prueba.con_trampa:
            self.escribir(self.aviso.TECLA)  # antes de vaciar la línea: si no la conociera, no deja rastro
            # Un error de sintaxis no hace saltar la trampa
            prueba.entero = (not prueba.varios or (2004 << 5) in self.pantalla.mode) and self.aviso.completo(comando)
        self.ejecutar(comando)

    def _siguiente(self):
        if not self.faltan:  # lo han parado entre paso y paso
            return self._guardar_historial()
        # Con un espacio delante, Fish no lo guarda en el historial: al final se guarda entero
        self.ejecutar(self.faltan.pop(0), " ")

    def _guardar_historial(self):
        try:
            self.aviso.historial.write_text(self.entera, encoding="utf-8")
        except OSError:
            return
        self.escribir(self.aviso.TECLA_FISH)

    def _acabado(self, valor):
        marca = self.aviso.leer(valor)
        if marca is None:
            return
        if not self.avisa:
            self.avisa = True
            self.aviso.lista(marca)
            return
        self.ultimo, antes = marca[0], self.ultimo
        prueba = self.prueba
        if prueba is None:
            return
        if not prueba.marcas:
            prueba.antes = antes
        prueba.marcas.append(marca)
        self.acabo = time.monotonic()
        if prueba.pasos:
            if marca[0] == 130:  # como si se hubiera mandado entero: Ctrl+C para también lo demás
                self.faltan = []
            if self.faltan:
                self.luego = self._siguiente
            elif len(prueba.marcas) <= len(prueba.pasos):
                self.luego = self._guardar_historial

    def recoger(self):
        """Cómo ha acabado el comando (ver Prueba.resultado), una vez; si aún no se sabe, None."""
        if (self.prueba is None or not self.prueba.marcas or self.faltan or self.luego or self.ocupada
                or time.monotonic() - self.acabo < self.REPOSO):
            return None
        prueba = self.prueba
        if len(prueba.marcas) < len(prueba.pasos) and prueba.marcas[-1][0] != 130:
            return None
        self.prueba = None
        return prueba.resultado()

    def cerrar(self):
        self.cola.clear()
        self.aviso.limpiar()
        if self.proceso and self.proceso.poll() is None:
            try:
                os.killpg(self.proceso.pid, signal.SIGHUP)
            except OSError:
                pass
        if self.maestro is not None:
            os.close(self.maestro)
            self.maestro = None
        if self.proceso:
            try:
                self.proceso.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass

    def entrar_root(self):
        self.entrando_hasta = time.monotonic() + 15
        self.prueba = None
        self.escribir("\x05\x15sudo -s\r")

    def salir_root(self):
        self.escribir("\x05\x15exit\r")

    def estado_root(self):
        if self.pid_root:
            return "si"
        if time.monotonic() < self.entrando_hasta:
            return "entrando"
        return "no"

    def vigilar(self):
        self._vigilar()
        if self.faltan:  # entre paso y paso
            self.ocupada = True

    def _vigilar(self):
        if self.maestro is None:
            return
        try:
            delante = os.tcgetpgrp(self.maestro)
        except OSError:
            return
        if delante == self.proceso.pid:
            if self.ocupada:
                self.entrando_hasta = 0
            self.pid_root = None
            self.ocupada = False
            return
        if self.pid_root and _stat(self.pid_root) is None:
            self.pid_root = None
        ahora = time.monotonic()
        if self.pid_root is None and (
                delante != self._mirado or (_nombre(delante) in ("sudo", "su", "doas")
                                            and ahora >= self._proxima_busqueda)):
            self._mirado = delante
            self._proxima_busqueda = ahora + (0.3 if self.estado_root() == "entrando" else 2)
            self.pid_root = _shell_root_debajo(self.proceso.pid)
            if self.pid_root:
                self.entrando_hasta = 0
        if self.pid_root:
            s = _stat(self.pid_root)
            self.ocupada = s is not None and s[2] != s[1]
        else:
            self.ocupada = True


FLECHAS = {"Up": "A", "Down": "B", "Right": "C", "Left": "D", "Home": "H", "End": "F",
           "KP_Up": "A", "KP_Down": "B", "KP_Right": "C", "KP_Left": "D",
           "KP_Home": "H", "KP_End": "F"}
TECLAS_TILDE = {"Insert": "2", "Delete": "3", "Prior": "5", "Next": "6",
                "KP_Insert": "2", "KP_Delete": "3", "KP_Prior": "5", "KP_Next": "6",
                "F5": "15", "F6": "17", "F7": "18", "F8": "19", "F9": "20", "F10": "21",
                "F11": "23", "F12": "24"}
TECLAS_F = {"F1": "P", "F2": "Q", "F3": "R", "F4": "S"}
ZOOM = {"plus": 1, "equal": 1, "KP_Add": 1, "minus": -1, "KP_Subtract": -1, "0": 0, "KP_0": 0}  # con Ctrl
INICIO_PEGADO, FIN_PEGADO = "\x1b[200~", "\x1b[201~"
NORMAL = ("default", "default", False, False, False, False, False)


def _bloques():
    """Los caracteres que son solo rectángulos: letra -> [(x1, y1, x2, y2)], en octavos de celda."""
    b = {" ": [], "▀": [(0, 0, 8, 4)], "▐": [(4, 0, 8, 8)], "▔": [(0, 0, 8, 1)], "▕": [(7, 0, 8, 8)]}
    for n in range(1, 9):
        b[chr(0x2580 + n)] = [(0, 8 - n, 8, 8)]
    for n in range(1, 8):
        b[chr(0x2590 - n)] = [(0, 0, n, 8)]
    cuartos = (0, 0, 4, 4), (4, 0, 8, 4), (0, 4, 4, 8), (4, 4, 8, 8)
    for letra, cuales in zip("▖▗▘▙▚▛▜▝▞▟", ("2", "3", "0", "023", "03", "012", "013", "1", "12", "123")):
        b[letra] = [cuartos[int(c)] for c in cuales]
    return b


BLOQUES = _bloques()
MIN_DIBUJO = 24  # cambios de color en una línea de bloques para ponerla como imagen


class Terminal(tk.Frame):
    LETRA, LETRA_MIN, LETRA_MAX = 10, 5, 24

    def __init__(self, padre, letra=LETRA):
        super().__init__(padre, bg=FONDO_TERMINAL, highlightthickness=1,
                         highlightbackground=BORDE)
        self.fuentes = {(negrita, cursiva): tkfont.Font(
            family=MONO, size=self._letra_valida(letra), weight="bold" if negrita else "normal",
            slant="italic" if cursiva else "roman")
            for negrita in (False, True) for cursiva in (False, True)}
        fuente = self.fuentes[False, False]
        self.ancho_celda = fuente.measure("M")
        self.alto_celda = fuente.metrics("linespace")

        barra = tk.Scrollbar(self, orient="vertical", bg=SUPERFICIE2, troughcolor=FONDO_TERMINAL,
                             activebackground=BORDE, bd=0, highlightthickness=0, relief="flat")
        self.texto = tk.Text(self, bg=FONDO_TERMINAL, fg=TEXTO, font=fuente, relief="flat",
                             bd=0, highlightthickness=0, padx=8, pady=6, wrap="none",
                             cursor="xterm", insertwidth=0, insertofftime=0,
                             selectbackground=ACENTO, selectforeground=TEXTO,
                             inactiveselectbackground=BORDE, yscrollcommand=barra.set,
                             spacing1=0, spacing2=0, spacing3=0, takefocus=True)
        barra.configure(command=self.texto.yview)
        barra.pack(side="right", fill="y")
        self.texto.pack(fill="both", expand=True)
        self.texto.tag_configure("cursor", background=BORDE, foreground=TEXTO)
        self.texto.tag_configure("nota", foreground=GRIS, font=self.fuentes[False, True])

        t = self.texto
        t.bind("<Key>", self._tecla)
        t.bind("<Button-1>", lambda _e: t.focus_set())
        t.bind("<ButtonRelease-2>", lambda _e: self._pegar("PRIMARY") or "break")
        t.bind("<ButtonRelease-3>", self._menu)
        for evento in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            t.bind(evento, self._rueda)
        # No se pone en «disabled»: cambiarlo en cada pintado obliga a Tk a redibujarlo todo
        for evento in ("<<Cut>>", "<<Paste>>", "<<PasteSelection>>", "<<Clear>>", "<<Undo>>", "<<Redo>>"):
            t.bind(evento, lambda _e: "break")
        t.bind("<Configure>", self._al_cambiar_tamano)
        t.bind("<FocusIn>", lambda _e: t.tag_configure("cursor", background=ACENTO_HOVER))
        t.bind("<FocusOut>", lambda _e: t.tag_configure("cursor", background=BORDE))

        self.sesion = None
        self.al_menu = None  # al_menu(menú): para añadirle más cosas
        self.al_zoom = None  # al_zoom(tamaño): para guardarlo
        self.fallo = False
        self.historial = 0
        self.filas_texto = 1
        self._puestas = [[]]  # los trozos de cada línea de la pantalla, tal como están en el texto
        self._tecleado = float("-inf")
        self._tardo = 0  # milisegundos del último pintado
        self._cursor_ant = None
        self._estilos = {}
        self._dibujos = {}  # nombre de la imagen -> (la imagen, sus celdas)
        self._limpiar_dibujos_en = 256
        self._estilos_hechos, self._limpiar_en = 0, MAX_ESTILOS
        self._pintar_pendiente = False
        self._ajuste_pendiente = None

    @classmethod
    def _letra_valida(cls, letra):
        if type(letra) is not int:
            return cls.LETRA
        return max(cls.LETRA_MIN, min(cls.LETRA_MAX, letra))

    def zoom(self, cambio):
        """Agranda (1) o encoge (-1) la letra; con 0 vuelve al tamaño normal."""
        fuente = self.fuentes[False, False]
        antes = fuente.cget("size")
        letra = self._letra_valida(antes + cambio) if cambio else self.LETRA
        if letra == antes:
            return
        for f in self.fuentes.values():
            f.configure(size=letra)
        self.ancho_celda = fuente.measure("M")
        self.alto_celda = fuente.metrics("linespace")
        for foto, celdas in self._dibujos.values():
            self._dibujar(foto, celdas)
        self._al_cambiar_tamano()
        if self.al_zoom:
            self.al_zoom(letra)

    def _arrancar(self, filas, columnas):
        self.sesion = Sesion(filas, columnas, self._al_atascar)
        try:
            self.sesion.arrancar()
        except OSError as error:
            self.sesion = None
            self.fallo = True
            self._nota(f"No se pudo iniciar la terminal. {error}")
            return
        self._cursor_ant = None
        self.filas_texto = -1
        self.tk.createfilehandler(self.sesion.maestro, tk.READABLE, self._al_leer)

    def _al_atascar(self, atascada):
        if self.sesion and self.sesion.maestro is not None:
            self.tk.createfilehandler(self.sesion.maestro, tk.READABLE | (tk.WRITABLE if atascada else 0),
                                      self._al_leer)

    def _al_leer(self, _fd, mascara):
        if mascara & tk.WRITABLE:
            self.sesion.vaciar()
        if not mascara & tk.READABLE:
            return
        if not self.sesion.leer():
            self._terminada()
            return
        if self._pintar_pendiente:
            return
        if self.sesion.leido <= 512 and time.monotonic() - self._tecleado < 0.1:
            self._pintar()  # lo que se acaba de teclear, sin esperar
            return
        self._pintar_pendiente = True
        self.after(max(12, min(100, self._tardo)), self._pintar)

    def _terminada(self):
        vieja = self.sesion
        self.tk.deletefilehandler(vieja.maestro)
        duro = time.monotonic() - vieja.empezo
        vieja.cerrar()
        p = vieja.pantalla
        p.subidas.extend(p.buffer[y] for y in range(p.cursor.y + 1))
        self._pintar()
        if duro < 2:
            self._nota(f"No se puede abrir la shell ({SHELL}).")
            self.sesion = None
            self.fallo = True
            return
        self._nota("— La shell se cerró: esta es una nueva —")
        self._arrancar(p.lines, p.columns)
        self._pintar()

    def cerrar(self):
        if self.sesion:
            self.tk.deletefilehandler(self.sesion.maestro)
            self.sesion.cerrar()

    def _nota(self, texto):
        t = self.texto
        t.insert(f"{self.historial + 1}.0", texto + "\n", "nota")
        self.historial += 1
        t.yview_moveto(1.0)

    def _pintar(self):
        """Pone en el texto solo las líneas que han cambiado. Las que suben al historial ya están escritas
        encima: se quedan donde están y las nuevas se añaden por abajo."""
        self._pintar_pendiente = False
        if not self.sesion:
            return
        empezo = time.monotonic()
        p = self.sesion.pantalla
        t = self.texto
        # Por líneas: con el historial lleno, una parte de mil ya son varias y no dejaría subir.
        abajo = int(t.index(f"@0,{t.winfo_height()}").split(".")[0]) >= int(t.index("end-1c").split(".")[0])

        if p.borrar_historial:
            p.borrar_historial = False
            if self.historial:
                t.delete("1.0", f"{self.historial + 1}.0")
                self.historial = 0
        if self.filas_texto != p.lines:
            t.delete(f"{self.historial + 1}.0", "end-1c")
            t.insert(f"{self.historial + 1}.0", "\n" * (p.lines - 1))
            self.filas_texto = p.lines
            self._puestas = [[] for _ in range(p.lines)]
            p.dirty.update(range(p.lines))

        c = p.cursor
        cursor = None if c.hidden else (c.y, min(c.x, p.columns - 1))
        if cursor != self._cursor_ant:
            for pos in (cursor, self._cursor_ant):
                if pos:
                    p.dirty.add(pos[0])
            self._cursor_ant = cursor

        lineas = [self._trozos(linea, None) for linea in p.subidas[-MAX_HISTORIAL:]]
        suben = len(lineas)
        p.subidas.clear()
        for y in range(p.lines):
            if suben or y in p.dirty:
                lineas.append(self._trozos(p.buffer[y], cursor[1] if cursor and cursor[0] == y else None))
            else:
                lineas.append(self._puestas[y])
        p.dirty.clear()
        cambian = [y for y, (nueva, puesta) in enumerate(zip(lineas, self._puestas)) if nueva != puesta]
        self._cambiar_lineas(lineas, cambian, abajo)
        if suben:
            trozos = []
            for nueva in lineas[p.lines:]:
                trozos += ["\n", (), *self._letras(nueva)]
            t.insert(f"{self.historial + p.lines}.end", *trozos)
            for y in range(p.lines, len(lineas)):
                self._poner_dibujo(self.historial + 1 + y, lineas[y])
            self.historial += suben
        self._puestas = lineas[suben:]
        if self.historial > MAX_HISTORIAL:
            sobran = self.historial - MAX_HISTORIAL
            t.delete("1.0", f"{sobran + 1}.0")
            self.historial -= sobran
        if len(self._estilos) > self._limpiar_en:
            self._quitar_estilos()

        if abajo:
            t.yview_moveto(1.0)
        self._tardo = int((time.monotonic() - empezo) * 1000)

    def _cambiar_lineas(self, lineas, cambian, juntas):
        """juntas: las seguidas, de golpe. Es mucho más rápido, pero mueve la vista: solo vale si luego se
        vuelve abajo. Y siempre borrar todo antes de escribir: alternando, a Tk le cuesta el triple."""
        tramos = []
        for y in cambian:
            if juntas and tramos and tramos[-1][1] == y - 1:
                tramos[-1][1] = y
            else:
                tramos.append([y, y])
        base = self.historial + 1
        for y1, y2 in tramos:
            self.texto.delete(f"{base + y1}.0", f"{base + y2}.end")
            if y2 > y1:  # que no cambien de número las de abajo
                self.texto.insert(f"{base + y1}.0", "\n" * (y2 - y1), ())
        for y1, y2 in tramos:
            if y2 > y1:
                self.texto.delete(f"{base + y1}.0", f"{base + y2}.0")
            trozos = list(self._letras(lineas[y1]))
            for y in range(y1 + 1, y2 + 1):
                trozos += ["\n", (), *self._letras(lineas[y])]
            if trozos:
                self.texto.insert(f"{base + y1}.0", *trozos)
            for y in range(y1, y2 + 1):
                self._poner_dibujo(base + y, lineas[y])

    @staticmethod
    def _es_dibujo(celdas):
        """Si son solo bloques de muchos colores. Con letras harían falta miles de estilos, y a Tk le
        cuesta repasarlos en cada tecla."""
        cambios, antes = 0, None
        for c in celdas:
            if c.data not in BLOQUES or c.underscore or c.strikethrough:
                return False
            color = c.fg, c.bg, c.reverse
            cambios += color != antes
            antes = color
        return cambios >= MIN_DIBUJO

    @staticmethod
    def _letras(trozos):
        """Lo que se escribe de esa línea: de un dibujo, nada."""
        return trozos if trozos and trozos[0] else ()

    def _poner_dibujo(self, linea, trozos):
        """Si esa línea es un dibujo (ver _trozos), pone su imagen, que con insert() no se puede."""
        if len(trozos) != 2 or trozos[0] or not trozos[1]:
            return
        if len(self._dibujos) >= self._limpiar_dibujos_en:  # las que ya no están en el texto
            puestas = {self.texto.image_cget(n, "image") for n in self.texto.image_names()}
            self._dibujos = {n: d for n, d in self._dibujos.items() if n in puestas}
            self._limpiar_dibujos_en = max(256, 2 * len(self._dibujos))
        celdas = trozos[1][1]
        foto = tk.PhotoImage(master=self)
        self._dibujos[str(foto)] = foto, celdas
        self._dibujar(foto, celdas)
        self.texto.image_create(f"{linea}.0", image=foto, align="top")

    def _dibujar(self, foto, celdas):
        ancho, alto, hechas = self.ancho_celda, self.alto_celda, {}
        filas = [[] for _ in range(alto)]
        for celda in celdas:
            clave = celda.data, celda.fg, celda.bg, celda.reverse
            trozo = hechas.get(clave)
            if trozo is None:
                letra, fondo = self._color(celda.fg, TEXTO), self._color(celda.bg, FONDO_TERMINAL)
                if celda.reverse:
                    letra, fondo = fondo, letra
                letra, fondo = bytes.fromhex(letra[1:]), bytes.fromhex(fondo[1:])
                trozo = [[fondo] * ancho for _ in range(alto)]
                for x1, y1, x2, y2 in BLOQUES[celda.data]:
                    x1, x2 = (int(x * ancho / 8 + 0.5) for x in (x1, x2))
                    y1, y2 = (int(y * alto / 8 + 0.5) for y in (y1, y2))
                    for y in range(y1, y2):
                        trozo[y][x1:x2] = [letra] * (x2 - x1)
                trozo = hechas[clave] = [b"".join(fila) for fila in trozo]
            for fila, puntos in zip(filas, trozo):
                fila.append(puntos)
        foto.configure(data=b"P6 %d %d 255\n" % (ancho * len(celdas), alto) + b"".join(map(b"".join, filas)),
                       format="ppm")

    def _quitar_estilos(self):
        """Los que ya no lleva ninguna letra. Si vuelven a salir, se hacen otra vez."""
        for clave, nombre in list(self._estilos.items()):
            if not self.texto.tag_nextrange(nombre, "1.0"):
                self.texto.tag_delete(nombre)
                del self._estilos[clave]
        self._limpiar_en = max(MAX_ESTILOS, 2 * len(self._estilos))

    def _trozos(self, linea, cursor_x):
        ancho = max(self.sesion.pantalla.columns, max(linea.keys(), default=-1) + 1)
        defecto = self.sesion.pantalla.default_char
        celdas = [linea[x] for x in range(ancho)]
        fin = ancho
        while fin and celdas[fin - 1] == defecto:
            fin -= 1
        if self._es_dibujo(celdas[:fin]):  # el cursor, encima de un dibujo, no se enseña
            return ["", ("dibujo", tuple(celdas[:fin]))]
        if cursor_x is not None:
            fin = max(fin, cursor_x + 1)
        trozos, letras, actuales, clave = [], [], None, None
        for x in range(fin):
            celda = celdas[x]
            if celda[1:8] != clave:  # en el orden de NORMAL
                clave = celda[1:8]
                estilo = self._estilo(celda)
            tags = estilo
            dato = celda.data
            if x == cursor_x:
                tags += ("cursor",)
                dato = dato or " "
            if tags != actuales:
                if letras:
                    trozos += ["".join(letras), actuales]
                letras, actuales = [], tags
            letras.append(dato)
        if letras:
            trozos += ["".join(letras), actuales]
        return trozos

    def _estilo(self, celda):
        clave = (celda.fg, celda.bg, celda.bold, celda.italics, celda.underscore,
                 celda.strikethrough, celda.reverse)
        if clave == NORMAL:
            return ()
        nombre = self._estilos.get(clave)
        if nombre is None:
            nombre = f"estilo{self._estilos_hechos}"
            self._estilos_hechos += 1
            letra, fondo = self._color(celda.fg, TEXTO), self._color(celda.bg, "")
            if celda.reverse:
                letra, fondo = fondo or FONDO_TERMINAL, letra
            # Solo lo que se salga de lo normal: con letra o rayas propias, Tk vuelve a medir las líneas
            otros = {}
            if celda.bold or celda.italics:
                otros["font"] = self.fuentes[celda.bold, celda.italics]
            if celda.underscore:
                otros["underline"] = True
            if celda.strikethrough:
                otros["overstrike"] = True
            self.texto.tag_configure(nombre, foreground=letra, background=fondo, **otros)
            self.texto.tag_raise("cursor")
            self.texto.tag_raise("sel")
            self._estilos[clave] = nombre
        return (nombre,)

    @staticmethod
    def _color(nombre, defecto):
        if nombre in COLORES_TERMINAL:
            return COLORES_TERMINAL[nombre]
        if re.fullmatch(r"[0-9a-fA-F]{6}", nombre):
            return "#" + nombre
        return defecto

    def _al_cambiar_tamano(self, _e=None):
        if self._ajuste_pendiente:
            self.after_cancel(self._ajuste_pendiente)
        self._ajuste_pendiente = self.after(60, self._ajustar)

    def _ajustar(self):
        self._ajuste_pendiente = None
        ancho = self.texto.winfo_width() - 2 * 8 - 2
        alto = self.texto.winfo_height() - 2 * 6
        columnas = max(20, ancho // self.ancho_celda)
        filas = max(4, alto // self.alto_celda)
        if self.fallo:
            return
        if self.sesion is None:
            self._arrancar(filas, columnas)
        else:
            self.sesion.redimensionar(filas, columnas)
        self._pintar()

    def enfocar(self):
        self.texto.focus_set()

    def _rueda(self, e):
        """Mueve el historial, o se la pasa al programa si la quiere. Con Mayús, siempre el historial;
        con Ctrl, el zoom."""
        abajo = e.num == 5 or getattr(e, "delta", 0) < 0
        if e.state & 0x4:
            self.zoom(-1 if abajo else 1)
            return "break"
        datos = None
        if self.sesion and not e.state & 0x1:
            datos = self.sesion.pantalla.rueda(abajo, (e.x - 8) // self.ancho_celda, (e.y - 6) // self.alto_celda)
        if datos:
            self.sesion.escribir(datos)
        else:
            self.texto.yview_scroll(3 if abajo else -3, "units")
        return "break"

    def _tecla(self, e):
        if not self.sesion:
            return "break"
        ks = e.keysym
        mayus, ctrl, alt = e.state & 0x1, e.state & 0x4, e.state & 0x8
        if ctrl and mayus and ks.lower() == "c":
            self._copiar()
            return "break"
        if ctrl and mayus and ks.lower() == "v":
            self._pegar("CLIPBOARD")
            return "break"
        if ctrl and not alt and ks in ZOOM:
            self.zoom(ZOOM[ks])
            return "break"
        if mayus and not ctrl and not alt and ks in ("Prior", "Next", "KP_Prior", "KP_Next"):
            self.texto.yview_scroll(1 if ks.endswith("Next") else -1, "pages")
            return "break"
        mod = 1 + (1 if mayus else 0) + (2 if alt else 0) + (4 if ctrl else 0)
        if ks in FLECHAS:
            if mod > 1:
                datos = f"\x1b[1;{mod}{FLECHAS[ks]}"
            elif (1 << 5) in self.sesion.pantalla.mode:
                datos = "\x1bO" + FLECHAS[ks]
            else:
                datos = "\x1b[" + FLECHAS[ks]
        elif ks in TECLAS_TILDE:
            datos = f"\x1b[{TECLAS_TILDE[ks]}" + (f";{mod}~" if mod > 1 else "~")
        elif ks in TECLAS_F:
            datos = "\x1bO" + TECLAS_F[ks]
        elif ks == "BackSpace":
            datos = ("\x1b" if alt else "") + ("\x08" if ctrl else "\x7f")
        elif ks == "ISO_Left_Tab":
            datos = "\x1b[Z"
        elif ctrl and ks == "space":
            datos = "\x00"
        elif e.char == "\x03" and not alt:
            self.sesion.parar()
            self.texto.yview_moveto(1.0)
            return "break"
        elif e.char:
            datos = ("\x1b" if alt else "") + e.char
        else:
            return "break"
        self._tecleado = time.monotonic()
        self.sesion.escribir(datos)
        self.texto.yview_moveto(1.0)
        return "break"

    def _copiar(self):
        try:
            seleccion = self.texto.get("sel.first", "sel.last")
        except tk.TclError:
            return
        self.clipboard_clear()
        self.clipboard_append(seleccion)

    def _pegar(self, de_donde):
        try:
            texto = self.selection_get(selection=de_donde)
        except tk.TclError:
            return
        if not self.sesion or not texto:
            return
        self.sesion.pegar(texto.replace("\r\n", "\n").replace("\n", "\r"))
        self.texto.focus_set()
        self.texto.yview_moveto(1.0)

    def _menu(self, e):
        m = menu(self)
        m.add_command(label="Copiar   (Ctrl+Mayús+C)", command=self._copiar)
        m.add_command(label="Pegar   (Ctrl+Mayús+V)", command=lambda: self._pegar("CLIPBOARD"))
        m.add_separator()
        m.add_command(label="Limpiar", command=self.limpiar)
        if self.al_menu:
            self.al_menu(m)
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def limpiar(self):
        if not self.sesion:
            return
        self.sesion.pantalla.borrar_historial = True
        self.sesion.vigilar()
        if not self.sesion.ocupada:
            self.sesion.escribir("\x0c")
        self._pintar()


class X11:
    """Lo que Tk no sabe pedirle a X: una ventana sin marco ni forma de moverla, enseñar solo un
    trozo de ella, y cuánto ocupa el marco de otra."""

    def __init__(self):
        self.x, self.forma = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXext.so.6")
        puntero, entero, largo = ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong
        self.x.XOpenDisplay.restype = puntero
        self.x.XInternAtom.restype = largo
        self.x.XInternAtom.argtypes = [puntero, ctypes.c_char_p, entero]
        self.x.XQueryTree.argtypes = [puntero, largo] + [puntero] * 4
        self.x.XChangeProperty.argtypes = [puntero, largo, largo, largo, entero, entero, puntero, entero]
        self.x.XGetWindowProperty.argtypes = [puntero, largo, largo, ctypes.c_long, ctypes.c_long,
                                              entero, largo] + [puntero] * 5
        self.x.XFree.argtypes = self.x.XFlush.argtypes = [puntero]
        self.forma.XShapeCombineRectangles.argtypes = [puntero, largo] + [entero] * 3 + [puntero] + [entero] * 3
        self.x.XDefaultRootWindow.argtypes, self.x.XDefaultRootWindow.restype = [puntero], largo
        self.x.XSendEvent.argtypes = [puntero, largo, entero, ctypes.c_long, puntero]
        self.pantalla = self.x.XOpenDisplay(None)
        if not self.pantalla:
            raise OSError("sin X11")

    def _de_fuera(self, ventana):
        """La que ve el escritorio: Tk mete la suya dentro de otra."""
        raiz, padre, hijas, n = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p(), ctypes.c_uint()
        self.x.XQueryTree(self.pantalla, ventana.winfo_id(), ctypes.byref(raiz), ctypes.byref(padre),
                          ctypes.byref(hijas), ctypes.byref(n))
        if hijas:
            self.x.XFree(hijas)
        return padre.value

    def _atomo(self, nombre):
        return self.x.XInternAtom(self.pantalla, nombre, 0)

    def fijar(self, ventana):
        """Sin marco, y que no se pueda mover, agrandar ni maximizar."""
        pistas = (ctypes.c_long * 5)(3, 0x20, 0, 0, 0)  # solo se puede cerrar; sin adornos
        atomo = self._atomo(b"_MOTIF_WM_HINTS")
        fuera = self._de_fuera(ventana)
        self.x.XChangeProperty(self.pantalla, fuera, atomo, atomo, 32, 0, pistas, 5)
        # Ni en la barra de tareas ni en Alt+Tab: es parte de la otra. Se pide con un mensaje al escritorio
        for uno, otro in ((b"_NET_WM_STATE_SKIP_TASKBAR", b"_NET_WM_STATE_SKIP_PAGER"),
                          (b"_KDE_NET_WM_STATE_SKIP_SWITCHER", None)):
            mensaje = (ctypes.c_long * 24)(33, 0, 1, self.pantalla, fuera, self._atomo(b"_NET_WM_STATE"), 32,
                                           1, self._atomo(uno), self._atomo(otro) if otro else 0, 1)
            self.x.XSendEvent(self.pantalla, self.x.XDefaultRootWindow(self.pantalla), 0, 0x180000, mensaje)
        self.x.XFlush(self.pantalla)

    def ensenar(self, ventana, ancho, alto, pulsar=None):
        """De la ventana, solo se ve ese trozo de la izquierda, y se puede pulsar en pulsar (si no, en todo él)."""
        fuera = self._de_fuera(ventana)
        for tipo, a in ((0, ancho), (2, ancho if pulsar is None else pulsar)):
            trozo = (ctypes.c_short * 4)(0, 0, max(0, a), alto)
            self.forma.XShapeCombineRectangles(self.pantalla, fuera, tipo, 0, 0, trozo, 1, 0, 0)
        self.x.XFlush(self.pantalla)

    def marco(self, ventana):
        """Lo que sobresale su marco: izquierda, derecha, arriba y abajo."""
        tipo, formato = ctypes.c_ulong(), ctypes.c_int()
        n, quedan, datos = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_long)()
        self.x.XGetWindowProperty(self.pantalla, self._de_fuera(ventana), self._atomo(b"_NET_FRAME_EXTENTS"),
                                  0, 4, 0, 6, ctypes.byref(tipo), ctypes.byref(formato), ctypes.byref(n),
                                  ctypes.byref(quedan), ctypes.byref(datos))
        if not datos:
            return 0, 0, 0, 0
        lados = tuple(datos[:4]) if n.value == 4 else (0, 0, 0, 0)
        self.x.XFree(datos)
        return lados


    def monitor(self, x):
        """De qué píxel a qué píxel, a lo ancho, va el monitor donde está x."""
        class Monitor(ctypes.Structure):
            _fields_ = [("n", ctypes.c_int)] + [(c, ctypes.c_short) for c in ("x", "y", "ancho", "alto")]
        xinerama, n = ctypes.CDLL("libXinerama.so.1"), ctypes.c_int()
        xinerama.XineramaQueryScreens.restype = ctypes.POINTER(Monitor)
        xinerama.XineramaQueryScreens.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        todos = xinerama.XineramaQueryScreens(self.pantalla, ctypes.byref(n))
        try:
            return next(((m.x, m.x + m.ancho) for m in todos[:n.value] if m.x <= x < m.x + m.ancho), None)
        finally:
            if todos:
                self.x.XFree(todos)


# En KDE las mueve a la vez el propio escritorio, en el mismo fotograma: siguiéndola desde aquí, la de
# la IA siempre iría un poco por detrás. No se instala: se carga al abrir y se quita al cerrar.
GUION_KWIN = """
const PID = %d, SEPARADA = %d;
let una = null, otra = null, reloj = null;
const caja = v => v.frameGeometry;
const pantalla = v => (v.output || workspace.activeScreen).geometry;

function pegar() {
    if (!una || !otra || una.minimized) return;
    const u = caja(una), o = caja(otra), p = pantalla(una);
    const dentro = una.fullScreen || una.maximizeMode === 3 || u.width + SEPARADA + o.width > p.width;
    const x = dentro ? Math.min(u.x + u.width, p.x + p.width) - o.width : u.x + u.width + SEPARADA;
    if (o.x !== x || o.y !== u.y || o.height !== u.height)
        otra.frameGeometry = {x: x, y: u.y, width: o.width, height: u.height};
}

function alSoltar() {  // si la de la IA se ha quedado fuera de todos los monitores, vuelven las dos
    if (!otra || otra.opacity < 0.5 || una.maximizeMode === 3 || una.fullScreen) return;
    const o = caja(otra), fin = o.x + o.width, y = o.y + 20;
    if (workspace.screens.some(s => fin > s.geometry.x && fin <= s.geometry.x + s.geometry.width
                                    && y >= s.geometry.y && y < s.geometry.y + s.geometry.height)) return;
    const p = pantalla(una), desde = caja(una).x, falta = fin - p.x - p.width;
    if (falta <= 0 || desde - falta < p.x) return;
    let paso = 0;
    reloj = new QTimer();
    reloj.interval = 8;
    reloj.timeout.connect(() => {
        paso += 1;
        const t = 1 - Math.pow(1 - paso / 25, 3), u = caja(una);
        una.frameGeometry = {x: Math.round(desde - falta * t), y: u.y, width: u.width, height: u.height};
        if (paso >= 25) reloj.stop();
    });
    reloj.start();
}

function mirar(v) {
    if (v.pid !== PID) return;
    if (!una && v.caption.indexOf("KERMINAL") === 0) {
        una = v;
        v.frameGeometryChanged.connect(pegar);
        v.interactiveMoveResizeStarted.connect(() => { if (reloj) reloj.stop(); });
        v.interactiveMoveResizeFinished.connect(alSoltar);
    } else if (!otra && v.caption.indexOf("IA") === 0) {
        otra = v;
        v.frameGeometryChanged.connect(pegar);
    }
    pegar();
}
workspace.windowList().forEach(mirar);
workspace.windowAdded.connect(mirar);
workspace.windowRemoved.connect(v => { if (v === una) una = null; if (v === otra) otra = null; });
"""


class Kwin:
    """Pone y quita ese guion."""

    def __init__(self):
        self.nombre = f"kerminal-{os.getpid()}"

    def _pedir(self, objeto, metodo, *datos):
        hecho = subprocess.run(["dbus-send", "--session", "--print-reply", "--reply-timeout=2000",
                                "--dest=org.kde.KWin", objeto, metodo, *datos],
                               capture_output=True, text=True, timeout=4, env=_entorno_terminal())
        if hecho.returncode:
            raise OSError(hecho.stderr.strip())
        return hecho.stdout

    def cargar(self, separada):
        """Devuelve si se ha podido (en otro escritorio, no)."""
        archivo = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(GUION_KWIN % (os.getpid(), separada))
                archivo = f.name
            numero = self._pedir("/Scripting", "org.kde.kwin.Scripting.loadScript",
                                 f"string:{archivo}", f"string:{self.nombre}").split()[-1]
            if int(numero) < 0:
                return False
            self._pedir(f"/Scripting/Script{numero}", "org.kde.kwin.Script.run")
            return True
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return False
        finally:
            if archivo:
                Path(archivo).unlink(missing_ok=True)

    def quitar(self):
        try:
            self._pedir("/Scripting", "org.kde.kwin.Scripting.unloadScript", f"string:{self.nombre}")
        except (OSError, subprocess.SubprocessError):
            pass


class PanelIA(tk.Toplevel):
    """La ventana que sale por la derecha de KERMINAL, pegada a ella: arriba, ChatGPT, Claude y Gemini;
    debajo, la web de la elegida (ver ia.py). Las otras, y todas al cerrarla, siguen abiertas por detrás."""

    IAS = (("chatgpt", "ChatGPT"), ("claude", "Claude"), ("gemini", "Gemini"))
    MINIMO = 360
    DURA = 380
    SEPARADA = 10  # píxeles entre las dos ventanas
    TIRA = 10      # a la derecha, de la que se tira para cambiar el ancho

    def __init__(self, raiz, al_soltar_teclado, hacer_sitio):
        """hacer_sitio(píxeles): con KERMINAL a pantalla completa no hay nada a su derecha; que
        deje libre esa parte."""
        super().__init__(raiz, bg=FONDO)
        self.withdraw()
        self.title("IA")
        self.raiz = raiz
        self.transient(raiz)  # encima de ella, y se minimizan juntas
        self.attributes("-type", "dialog")
        self.focusmodel("active")  # el teclado se lo pide cada web al pulsarla
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.al_soltar_teclado, self.hacer_sitio = al_soltar_teclado, hacer_sitio
        try:
            self.x11 = X11()
        except (OSError, AttributeError):
            self.x11 = None
        self.ancho, self.visto, self.abierto = 460, 0, False
        self.kwin, self.guiada = Kwin(), False  # guiada: la mueve el escritorio
        self.sitio = 0      # lo que le ha dejado libre KERMINAL
        self.puesta = None  # dónde y de qué tamaño se ha puesto
        raiz.bind("<Configure>", self._la_otra_cambia, add=True)
        # Ya puesta, sin que se vea nada: así el escritorio no le añade su propia animación al salir
        raiz.after(200, self._poner)
        self.bind("<Configure>", self._si_se_mueve)
        self.actual, self.huecos, self.procesos, self.centros = None, {}, {}, {}
        self.cargando, self.tamanos = set(), {}
        self.con_teclado = False  # lo tiene una web
        self.avisos = queue.Queue()
        self._tamano = self._parar = self._parar_raya = self._parar_web = None

        # Sale de detrás de KERMINAL: lo de dentro se desliza y solo se enseña lo que ya ha salido
        self.dentro = tk.Frame(self, bg=FONDO, highlightthickness=1, highlightbackground=BORDE)
        tira = self.tira = tk.Frame(self.dentro, bg=FONDO, cursor="sb_h_double_arrow",
                                    width=self.TIRA)
        tira.pack(side="right", fill="y")
        self.guia = tk.Frame(tira, bg=FONDO, width=2)
        self.guia.place(relx=0.5, rely=0.5, relheight=0.12, anchor="center")
        color = lambda a, b: animar(tira, 140, lambda p: self.guia.configure(  # noqa: E731
            bg=mezclar(a, b, p)))
        tira.bind("<Enter>", lambda _e: color(FONDO, ACENTO))
        tira.bind("<Leave>", lambda _e: color(ACENTO, FONDO))
        for w in (tira, self.guia):
            w.bind("<B1-Motion>", self._estirar)

        barra = tk.Frame(self.dentro, bg=FONDO)
        barra.pack(fill="x", padx=(10, 0), pady=(10, 8))
        self.pestanas = {}
        for i, (ia, nombre) in enumerate(self.IAS):
            barra.columnconfigure(i, weight=1, uniform="ia")
            boton = self.pestanas[ia] = Boton(barra, nombre, lambda ia=ia: self.elegir(ia), pady=4)
            boton.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
        self.raya = tk.Frame(barra, bg=ACENTO_HOVER, height=2)
        for boton in self.pestanas.values():
            boton.bind("<Configure>", lambda _e: self._poner_raya())

        caja = tk.Frame(self.dentro, bg=SUPERFICIE, highlightthickness=1, highlightbackground=BORDE)
        caja.pack(fill="both", expand=True, padx=(10, 0), pady=(0, 10))
        self.cuerpo = tk.Frame(caja, bg=SUPERFICIE)
        self.cuerpo.pack(fill="both", expand=True)
        self.eleccion = etiqueta(self.cuerpo, "Elige una IA", bg=SUPERFICIE, fg=TEXTO,
                                 font=(FUENTE, 13, "bold"))
        self.eleccion.place(relx=0.5, rely=0.45, anchor="center")
        self._leer()
        self._vigilar()

    # ---------- Salir, entrar y seguir a KERMINAL ----------
    def _poner(self):
        if self.puesta or not self.x11:
            return
        self._pegar()
        self._ver(0)
        self.deiconify()
        self.update_idletasks()
        self.x11.fijar(self)
        self._pegar()

        def cargar():  # hilo aparte: que no se pare nada mientras contesta
            if self.kwin.cargar(self.SEPARADA):
                self.avisos.put((None, b"g"))
        threading.Thread(target=cargar, daemon=True).start()

    def alternar(self):
        self.abierto = not self.abierto
        if self._parar:
            self._parar()
        self._poner()
        if not self.abierto:
            self._deslizar()
            return self._devolver_teclado()
        if not self.x11:
            self.deiconify()
        # Primero le hace sitio KERMINAL, si hace falta, y luego sale
        self._pegar()
        aparta, libre = self._cuanto_se_aparta(), self._libre()
        x, y = self._marco()[:2]
        desde = self.sitio
        if aparta:
            self._parar = animar(self, 200, lambda p: self.raiz.geometry(f"+{x - round(aparta * p)}+{y}"),
                                 self._deslizar)
        elif libre != desde:
            self._parar = animar(self, 200, lambda p: self._dejar(round(desde + (libre - desde) * p)),
                                 self._deslizar)
        else:
            self._deslizar()

    def _deslizar(self):
        """Sale hacia la derecha a la vez que aparece, o se mete hacia la izquierda a la vez que se va."""
        desde, hasta = self.visto, self.ancho if self.abierto else 0

        def paso(p):
            self._ver(round(desde + (hasta - desde) * p))
            if self.abierto:
                repintar(self)  # lo que ha cambiado de tamaño mientras no se veía

        def fin():
            if self.abierto:
                return
            if not self.x11:
                self.withdraw()
            libre = self.sitio
            if libre:
                self._parar = animar(self, 200, lambda p: self._dejar(round(libre * (1 - p))))
        self._parar = animar(self, self.DURA, paso, fin)

    def _libre(self):
        return 0 if self._cabe() else self.ancho + self.SEPARADA

    def _dejar(self, sitio):
        if sitio != self.sitio:
            self.sitio = sitio
            self.hacer_sitio(sitio)

    def _marco(self):
        """Dónde está KERMINAL, con su marco: izquierda, arriba, derecha y abajo."""
        izq, der, arriba, abajo = self.x11.marco(self.raiz) if self.x11 else (0, 0, 0, 0)
        x, y = self.raiz.winfo_rootx(), self.raiz.winfo_rooty()
        return (x - izq, y - arriba, x + self.raiz.winfo_width() + der, y + self.raiz.winfo_height() + abajo)

    def _monitor(self):
        x1, _y1, x2, _y2 = self._marco()
        try:
            suyo = self.x11.monitor((x1 + x2) // 2)
        except (OSError, AttributeError):
            suyo = None
        return suyo or (0, self.raiz.winfo_screenwidth())

    def _cabe(self):
        x1, _y1, x2, _y2 = self._marco()
        izquierda, derecha = self._monitor()
        return (not self.raiz.attributes("-zoomed") and not self.raiz.attributes("-fullscreen")
                and x2 - x1 + self.SEPARADA + self.ancho <= derecha - izquierda)

    def _cuanto_se_aparta(self):
        """Si a la derecha no queda sitio, lo que KERMINAL tiene que irse a la izquierda."""
        if not self._cabe():
            return 0
        return max(0, self._marco()[2] + self.SEPARADA + self.ancho - self._monitor()[1])

    def _pegar(self):
        if self.abierto is False and not self.visto and self.raiz.state() != "normal":
            return
        _x1, y1, x2, y2 = self._marco()
        x = x2 + self.SEPARADA
        if not self._cabe():  # dentro de lo que ocupa KERMINAL, que le deja su sitio
            x = min(x2, self._monitor()[1]) - self.ancho
        self.puesta = self.ancho, y2 - y1, x, y1
        self.geometry(("%dx%d" % self.puesta[:2]) if self.guiada else "%dx%d+%d+%d" % self.puesta)

    def _la_otra_cambia(self, e):
        if e.widget is not self.raiz or not self.puesta:
            return
        tamano = e.width, e.height
        if self.guiada and tamano == self._tamano:
            return  # solo se ha movido: eso es cosa del escritorio
        self._tamano = tamano
        self._pegar()
        if self.visto:
            self._ver(self.visto)
            self._dejar(self._libre())

    def _si_se_mueve(self, e):
        """No se puede separar: si el escritorio la ha llevado a otro sitio, vuelve."""
        if not self.guiada and e.widget is self and self.visto and self.puesta:
            self.after(60, self._volver)

    def _volver(self):
        if not self.guiada and self.visto and (self.winfo_rootx(), self.winfo_rooty()) != self.puesta[2:]:
            self._pegar()

    def _ver(self, ancho):
        self.visto = ancho
        self.attributes("-alpha", ancho / self.ancho)
        # Escondida, en KDE basta con que sea transparente y deje pasar los clics: recortada del todo,
        # la web no se pintaría si mientras cambia de tamaño
        entera = self.guiada and not ancho
        self.dentro.place(x=0 if entera else ancho - self.ancho, y=0, width=self.ancho, relheight=1)
        if self.x11:
            self.x11.ensenar(self, self.ancho if entera else ancho, self.puesta[1], ancho)

    def _estirar(self, e):
        if not self.abierto or self.visto != self.ancho:
            return
        tope = self._monitor()[1] - self.winfo_rootx()
        self.ancho = max(self.MINIMO, min(e.x_root - self.winfo_rootx() + self.TIRA // 2, tope))
        self._pegar()
        self._ver(self.ancho)
        self._dejar(self._libre())

    # ---------- Elegir ----------
    def elegir(self, ia):
        antes = self.actual
        if ia == antes or not self.abierto:
            return
        self.actual = ia
        for otra, boton in self.pestanas.items():
            boton.cambiar(boton.cget("text"), "elegido" if otra == ia else "normal")
        self._mover_raya()
        if self._parar_web:
            self._parar_web()
        if ia not in self.huecos:
            hueco = self.huecos[ia] = tk.Frame(self.cuerpo, bg=SUPERFICIE)
            hueco.bind("<Configure>", lambda e: self._cambia_tamano(ia, e.width, e.height))
        self.eleccion.place_forget()
        orden = [n for n, _nombre in self.IAS]
        lado = 1 if antes is None or orden.index(ia) > orden.index(antes) else -1
        for otra, hueco in self.huecos.items():
            if otra not in (ia, antes):
                hueco.place_forget()

        def paso(p):  # la nueva entra por su lado y empuja a la otra
            self.huecos[ia].place(relx=lado * (1 - p), y=0, relwidth=1, relheight=1)
            if antes:
                self.huecos[antes].place(relx=-lado * p, y=0, relwidth=1, relheight=1)

        def fin():
            if antes:
                self.huecos[antes].place_forget()
            if ia not in self.procesos:
                self._abrir(ia)
        if ia not in self.procesos and ia not in self.centros:
            self._centro(ia, cargando=True)
        self._parar_web = animar(self, 260, paso, fin)
        self._devolver_teclado()

    def _sitio_raya(self):
        boton = self.pestanas[self.actual]
        return boton.winfo_x(), boton.winfo_width(), boton.winfo_height()

    def _poner_raya(self):
        if self.actual:
            if self._parar_raya:
                self._parar_raya()
            x, ancho, alto = self._sitio_raya()
            self.raya.place(x=x, y=alto - 2, width=ancho)
            self.raya.lift()

    def _mover_raya(self):
        x, ancho, alto = self._sitio_raya()
        ya = self.raya.winfo_ismapped()
        x0, ancho0 = (self.raya.winfo_x(), self.raya.winfo_width()) if ya else (x + ancho // 2, 1)
        if self._parar_raya:
            self._parar_raya()
        self.raya.lift()
        self._parar_raya = animar(self, 260, lambda p: self.raya.place(
            x=round(x0 + (x - x0) * p), y=alto - 2, width=max(1, round(ancho0 + (ancho - ancho0) * p))))

    # ---------- Las webs ----------
    @staticmethod
    def _python():
        """El Python que tiene el navegador: el de .venv o, si no hay, con el que va esto."""
        python = AQUI / ".venv" / "bin" / "python"
        if python.exists():
            return str(python)
        return None if getattr(sys, "frozen", False) else sys.executable

    @staticmethod
    def _programa():
        """Dónde está ia.py (dentro del .pyz no se puede ejecutar: se saca)."""
        if not getattr(__loader__, "archive", None):
            return Path(__file__).with_name("ia.py")
        destino = PERFIL_IA / "ia.py"
        _guardar_texto(destino, _recurso("ia.py").decode("utf-8"))
        return destino

    def _abrir(self, ia):
        python, hueco = self._python(), self.huecos[ia]
        if python is None:
            return self._faltan(ia)
        self._centro(ia, cargando=True)
        self.update_idletasks()
        leer, escribir = os.pipe()
        try:
            PERFIL_IA.mkdir(mode=0o700, exist_ok=True)
            with open(PERFIL_IA / f"{ia}.log", "w", encoding="utf-8") as salida:
                self.procesos[ia] = subprocess.Popen(
                    [python, "-B", str(self._programa()), ia, str(PERFIL_IA), str(hueco.winfo_id()),
                     str(hueco.winfo_width()), str(hueco.winfo_height())],
                    stdin=subprocess.PIPE, stdout=salida, stderr=subprocess.STDOUT, text=True,
                    pass_fds=(escribir,), env={**_entorno_terminal(), "AVISAR": str(escribir)})
        except OSError as error:
            os.close(leer)
            return self._centro(ia, "No se pudo abrir", str(error))
        finally:
            os.close(escribir)
        threading.Thread(target=self._escuchar, args=(ia, leer), daemon=True).start()

    def _escuchar(self, ia, canal):
        """Hilo aparte: lo que avisa ia.py. Tkinter, solo desde el principal: ver _leer."""
        with open(canal, "rb", buffering=0) as avisos:
            while letra := avisos.read(1):
                self.avisos.put((ia, letra))

    def _leer(self):
        while not self.avisos.empty():
            ia, letra = self.avisos.get()
            if letra == b"l":
                self._enviar(ia, {"salir": True})
                self.cargando.discard(ia)
            elif letra == b"t":
                self.con_teclado = True
            elif letra == b"g":
                self.guiada = True
                self._ver(self.visto)
        self.after(40, self._leer)

    def _enviar(self, ia, aviso):
        proceso = self.procesos.get(ia)
        if proceso is None or proceso.poll() is not None:
            return
        try:
            proceso.stdin.write(json.dumps(aviso) + "\n")
            proceso.stdin.flush()
        except OSError:
            pass  # se acaba de cerrar: lo verá _vigilar

    def _cambia_tamano(self, ia, ancho, alto):
        if self.tamanos.get(ia):
            self.after_cancel(self.tamanos[ia])
        self.tamanos[ia] = self.after(40, self._enviar, ia, {"tamano": [ancho, alto]})

    def _vigilar(self):
        for ia, proceso in list(self.procesos.items()):
            codigo = proceso.poll()
            if codigo is None:
                continue
            del self.procesos[ia]
            if codigo == 3:  # FALTAN_LIBRERIAS, en ia.py
                self._faltan(ia)
            else:
                self._centro(ia, f"{dict(self.IAS)[ia]} se ha cerrado", f"perfil-ia/{ia}.log")
        self.after(500, self._vigilar)

    def _faltan(self, ia):
        self._centro(ia, "Falta el navegador", "python3 -m venv .venv\n"
                     ".venv/bin/pip install -r requirements-ia.txt")

    # ---------- En medio del hueco: la carga o lo que ha fallado ----------
    def _centro(self, ia, titulo="", detalle="", cargando=False):
        if ia in self.centros:
            self.centros.pop(ia).destroy()
        self.cargando.discard(ia)
        centro = self.centros[ia] = tk.Frame(self.huecos[ia], bg=SUPERFICIE)
        centro.place(relx=0.5, rely=0.45, anchor="center")
        if cargando:
            self.cargando.add(ia)
            aro = tk.Canvas(centro, width=52, height=52, bg=SUPERFICIE, highlightthickness=0)
            aro.pack()
            aro.create_oval(5, 5, 47, 47, outline=BORDE, width=3)
            arco = aro.create_arc(5, 5, 47, 47, outline=ACENTO_HOVER, width=3, style="arc")
            return self._girar(ia, aro, arco)
        etiqueta(centro, titulo, bg=SUPERFICIE, fg=TEXTO, font=(FUENTE, 13, "bold")).pack()
        etiqueta(centro, detalle, bg=SUPERFICIE, font=(MONO, 9), wraplength=320).pack(pady=(6, 12))
        Boton(centro, "Reintentar", lambda: self._abrir(ia), "principal").pack()

    def _girar(self, ia, aro, arco):
        if not aro.winfo_exists():
            return
        if ia in self.cargando and ia == self.actual:
            ahora = time.monotonic()
            vaiven = abs((ahora * 0.9) % 2 - 1)
            aro.itemconfigure(arco, start=(-ahora * 300) % 360, extent=40 + 200 * vaiven)
        self.after(16 if ia in self.cargando else 500, self._girar, ia, aro, arco)

    # ---------- El teclado ----------
    def _devolver_teclado(self):
        if self.con_teclado:
            self.con_teclado = False
            self.al_soltar_teclado()

    def cerrar(self):
        if self.guiada:
            self.kwin.quitar()
        for proceso in self.procesos.values():
            try:
                proceso.stdin.close()  # lo nota y se cierra solo, guardando la sesión
            except OSError:
                pass


class Red(tk.Canvas):
    """El fondo de la ventana: una red vaporwave en perspectiva, con una ola de luz que se aleja y
    vuelve. Encima van los paneles, así que solo se dibuja lo que queda a la vista."""

    CUADRO = 100   # píxeles del cuadro más cercano
    TROZO = 20     # lo que mide como mucho cada trozo de línea: la luz cambia de uno a otro
    HORIZONTE = 0.42  # cuánto queda por encima de la ventana, en altos de ventana
    FRENO = 2.0    # cuánto frena la ola al alejarse, además de lo que ya da la perspectiva
    OLA = 1.6      # lo ancha que es la ola, en cuadros
    VUELTA = 11    # segundos que tarda en ir y volver
    CADA = 42      # milisegundos entre fotogramas: todo se mueve a la vez, para que el escritorio pinte menos
    TONOS = 8      # colores distintos de la luz por cada OLA de distancia

    def __init__(self, padre, ocupada):
        """ocupada(): si la terminal tiene cosas que pintar; entonces la red va más despacio."""
        super().__init__(padre, bg=FONDO, highlightthickness=0, bd=0)
        self.ocupada = ocupada
        self.tapado = []     # los paneles: x1, y1, x2, y2
        self.franjas = []    # [distancia, tono puesto, línea, resplandor]
        self.fuegos = []     # (ver Fuego)
        self.titulos = []    # (ver Titulo)
        self.animada = True
        self.colores = []    # (línea, resplandor), de lo más fuerte de la ola a sin luz
        for i in range(3 * self.TONOS + 1):
            d = i / self.TONOS
            color = mezclar(RED, RED_NEON, math.exp(-d * d / 2) if d < 3 else 0)
            color = mezclar(color, RED_CENTRO, 0.75 * math.exp(-d * d * 2.5))
            self.colores.append((color, mezclar(FONDO, color, 0.28)))
        self.lejos = 1
        self.tiempo, self.antes, self.pintada = 0, time.monotonic(), 0
        self.a_la_vista = True
        self._pendiente = False
        self.bind("<Visibility>", self._visible)
        self.after(self.CADA, self._animar)

    def _visible(self, e):
        self.a_la_vista = str(e.state) != "VisibilityFullyObscured"

    def tapar(self, paneles):
        self.tapado = paneles
        if not self._pendiente:
            self._pendiente = True
            self.after_idle(self._dibujar)

    def _se_ve(self, x1, y1, x2, y2):
        x1, x2 = min(x1, x2), max(x1, x2)
        return not any(a <= x1 and x2 <= c and b <= y1 and y2 <= d for a, b, c, d in self.tapado)

    def _dibujar(self):
        self._pendiente = False
        self.delete("red")
        self.franjas = []
        ancho, alto = self.winfo_width(), self.winfo_height()
        if ancho < 50 or alto < 50:
            return
        # El horizonte queda por encima de la ventana: arriba las líneas no se amontonan
        horizonte = -self.HORIZONTE * alto
        hondo = alto - horizonte
        cerca = max(2, hondo / self.CUADRO - 1)
        self.lejos = cerca * hondo / -horizonte - cerca
        medio = ancho / 2

        def altura(z):
            return horizonte + hondo * cerca / (cerca + z)
        lados = math.ceil(medio / self.CUADRO * hondo / -horizonte) + 1
        cortes = []  # de lejos, los cuadros son bajos y no hace falta partirlos
        for cuadro in range(math.ceil(self.lejos)):
            trozos = max(1, math.ceil((altura(cuadro) - altura(cuadro + 1)) / self.TROZO))
            cortes += [(cuadro + i / trozos, 1 / trozos) for i in range(trozos)]
        for n, (z, largo) in enumerate(cortes):
            y2, y1 = altura(z), altura(z + largo)
            lineas = []
            if z == int(z) and n:
                lineas.append((0, y2, ancho, y2))
            for lado in range(-lados, lados + 1):
                xa, xb = (medio + lado * self.CUADRO * (y - horizonte) / hondo for y in (y1, y2))
                if max(xa, xb) >= 0 and min(xa, xb) <= ancho and self._se_ve(xa, y1, xb, y2):
                    lineas.append((xa, y1, xb, y2))
            linea, luz = f"linea{n}", f"luz{n}"
            cerca_de = cerca / (cerca + z)  # de 1, abajo, a casi 0 en el horizonte
            grueso = max(1, round(3 * cerca_de ** 1.5))
            for puntos in lineas:
                self.create_line(*puntos, width=grueso + max(2, round(6 * cerca_de ** 1.5)),
                                 tags=("red", "luz", luz))
                self.create_line(*puntos, width=grueso, tags=("red", linea))
            if lineas:
                self.franjas.append([z, None, linea, luz])
        self.tag_lower("red")
        self.tag_lower("luz")
        self._iluminar()

    def _iluminar(self):
        """Da a cada franja el color que le toca según lo lejos que esté de la ola."""
        parte = self.tiempo / self.VUELTA % 1
        borde = 3 * self.OLA
        ida = 1 - abs(2 * parte - 1)  # de 0 a 1 al alejarse, y de vuelta
        avance = (1 - math.exp(-self.FRENO * ida)) / (1 - math.exp(-self.FRENO))
        frente = avance * (self.lejos + 1.45 * borde) - borde
        ultimo = len(self.colores) - 1
        for franja in self.franjas:
            tono = min(ultimo, round(abs(franja[0] - frente) / self.OLA * self.TONOS))
            if tono != franja[1]:
                franja[1] = tono
                linea, luz = self.colores[tono]
                self.itemconfigure(franja[2], fill=linea)
                self.itemconfigure(franja[3], fill=luz)

    def _animar(self):
        ahora = time.monotonic()
        if self.a_la_vista and self.winfo_viewable() and self.winfo_toplevel().state() == "normal":
            if self.animada:
                self.tiempo += min(ahora - self.antes, 0.15)
            if not self.ocupada() or ahora - self.pintada > 0.25:
                self.pintada = ahora
                # Cada cosa se pinta por su lado: juntas, Tk repinta todo lo que hay entre ellas
                for fuego in self.fuegos:
                    if fuego.paso(self.animada):
                        self.update_idletasks()
                if self.animada:
                    self._iluminar()
                    for titulo in self.titulos:
                        titulo.bajar()
        self.antes = ahora
        self.after(self.CADA if self.animada else 250, self._animar)


class Fuego:
    """Llamas encima de un título, siempre encendidas y con algún fogonazo blanco. Se dibujan en la
    red, por detrás de todo lo demás, y es ella la que las mueve."""

    ARCHIVO, ANCHO, ALTO = "llamas.png", 396, 24  # (ver generar_llamas.py)
    FOTOGRAMAS, PAUSA = 32, 130
    # Los fogonazos van en ráfagas. En segundos, al azar entre esos dos
    ENTRE, SEGUIDO, DURA, CUANTOS = (6, 15), (0.05, 0.12), (0.04, 0.12), (1, 3)

    def __init__(self, red, titulo=None):
        self.red, self.titulo = red, titulo
        try:
            self.hoja = tk.PhotoImage(master=red._root(), data=_recurso(self.ARCHIVO), format="png")
        except (OSError, tk.TclError) as error:
            print(f"No se pudo cargar {self.ARCHIVO}: {error}", file=sys.stderr)
            return
        self.dibujos = []  # uno al lado de otro, hasta llenar el ancho
        self.fotos = {}    # (blanca, fotograma) -> su imagen: se prepara una vez, porque es lo que más gasta
        self.trozo = 0     # el ancho de cada una
        self.puesta = self.sitio = None
        self.quedan, self.blanca = 0, False
        self.toca = time.monotonic() + random.uniform(*self.ENTRE)
        self.adelanto = random.randrange(self.FOTOGRAMAS)  # que no ardan todas a la vez igual
        red.fuegos.append(self)

    def _donde(self):
        """Izquierda, borde sobre el que arde y ancho."""
        t = self.titulo
        return t.winfo_x(), t.winfo_y(), t.winfo_width()

    def _fogonazo(self, ahora):
        if ahora >= self.toca:
            self.blanca = not self.blanca
            if self.blanca:
                self.quedan = (self.quedan or random.randint(*self.CUANTOS)) - 1
                espera = self.DURA
            else:
                espera = self.SEGUIDO if self.quedan else self.ENTRE
            self.toca = ahora + random.uniform(*espera)
        return self.blanca

    def paso(self, animado=True):
        """Lo llama la red en cada fotograma. Devuelve si ha cambiado."""
        ahora, sitio = time.monotonic(), self._donde()
        if sitio != self.sitio:
            self._colocar(*sitio)
            self.sitio, self.puesta = sitio, None
        n = (int(ahora * 1000 / self.PAUSA) * animado + self.adelanto) % self.FOTOGRAMAS
        puesta = animado and self._fogonazo(ahora), n
        if puesta == self.puesta:
            return False
        self.puesta = puesta
        foto = self._foto(*puesta)
        for dibujo in self.dibujos:
            self.red.itemconfigure(dibujo, image=foto)
        return True

    def _colocar(self, x, y, ancho):
        trozo = max(1, min(ancho, self.ANCHO))
        if trozo != self.trozo:
            self.trozo = trozo
            self.fotos.clear()
        hacen_falta = math.ceil(ancho / trozo)
        while len(self.dibujos) > hacen_falta:
            self.red.delete(self.dibujos.pop())
        while len(self.dibujos) < hacen_falta:
            self.dibujos.append(self.red.create_image(0, 0, anchor="sw"))
        for i, dibujo in enumerate(self.dibujos):
            self.red.coords(dibujo, x + i * trozo, y)

    def _foto(self, blanca, n):
        foto = self.fotos.get((blanca, n))
        if foto is None:
            foto = tk.PhotoImage(master=self.red._root(), width=self.trozo, height=self.ALTO)
            x, y = blanca * self.ANCHO, n * self.ALTO
            self.red.tk.call(foto, "copy", self.hoja, "-from", x, y, x + self.trozo, y + self.ALTO)
            self.fotos[blanca, n] = foto
        return foto


class FuegoAbajo(Fuego):
    """El del borde de abajo de la ventana, de lado a lado y más alto."""

    ARCHIVO, ANCHO, ALTO = "llamas_abajo.png", 560, 68
    ENTRE, CUANTOS = (9, 20), (1, 2)

    def _donde(self):
        return 0, self.red.winfo_height(), self.red.winfo_width()


class App:
    MARGEN = 28     # por donde se ve la red: alrededor de los paneles y entre ellos
    ARRIBA = 26     # aquí y encima de SUPERUSUARIO van las llamas de los títulos
    BAJO_TITULO = 12
    ABAJO = 58      # y aquí, las de abajo
    BAJO_ROOT = 5   # SUPERUSUARIO, más junto
    MIN_TERMINAL, MIN_LISTA = 425, 375

    def __init__(self, raiz):
        self.raiz = raiz
        self.base = Base(BASE)
        self.comandos = self.base.lista()
        self.ajustes = cargar_ajustes()
        self.en_marcha = None
        self.probando = None   # (comando, su sesión): del que falta saber cómo acaba
        self.resultados = {}   # id del comando -> cómo acabó (ver Prueba.resultado)
        self.marcas = {}       # id del comando -> dónde se enseña
        self._gracia = 0
        self.botones = {}
        self.textos = []
        self._estado = None
        self._abriendo_chats = False

        raiz.title("KERMINAL")
        raiz.configure(bg=FONDO)
        raiz.geometry("1180x700")
        raiz.minsize(884, 480)
        raiz.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.f_mono = tkfont.Font(family=MONO, size=9)
        self.f_nombre = tkfont.Font(family=FUENTE, size=11, weight="bold")

        fondo = self.fondo = Red(raiz, lambda: self.terminal._pintar_pendiente)
        fondo.pack(fill="both", expand=True)
        self.sitio_ia, self.ancho_lista, self._agarre = 0, 380, None
        self._texto_estado, self._sitio_estado, self.hueco = "", (0, 0, 0), (0, 0, 0)
        self.sitio_marca = 0, 0
        self.f_estado = tkfont.Font(family=FUENTE, size=10)
        self.t_terminal, self.t_comandos, self.t_root = (
            Titulo(fondo, texto) for texto in ("TERMINAL", "COMANDOS", "SUPERUSUARIO"))
        self.estado = etiqueta(fondo, "", bg="#000000", font=self.f_estado, padx=8, pady=3)

        # El uso de Claude: solo se ve mientras Claude Code está en marcha en la terminal
        self.uso, self.uso_puesto = uso.BarrasUso(fondo, COLORES_USO, FUENTE, _entorno_terminal), False
        self.boton_limpiar = Boton(fondo, "Limpiar", lambda: self.terminal.limpiar(),
                                   padx=10, pady=4)
        self.boton_chats = Boton(fondo, "💬", self.abrir_chats, padx=10, pady=4)  # solo con Claude Code
        self.boton_menu = Boton(fondo, "Añadir al menú", self._crear_acceso, padx=10, pady=4)
        self.falta_acceso = not _ruta_acceso().exists()
        self.terminal = Terminal(fondo, self.ajustes.get("letra", Terminal.LETRA))
        self.terminal.al_zoom = lambda letra: self._ajustar("letra", letra)
        self.boton_ia = Boton(fondo, "IA", self.alternar_ia, pady=4)
        self.boton_nuevo = Boton(fondo, "+ Nuevo", self.nuevo, "principal", pady=4)
        self.caja_root = self._caja_root(fondo)
        caja = self.caja_lista = tk.Frame(fondo, bg=SUPERFICIE, highlightthickness=1,
                                          highlightbackground=BORDE)
        barra = tk.Scrollbar(caja, orient="vertical", bg=SUPERFICIE2, troughcolor=SUPERFICIE,
                             activebackground=BORDE, bd=0, highlightthickness=0, relief="flat")
        self.lienzo = tk.Canvas(caja, bg=SUPERFICIE, highlightthickness=0,
                                yscrollcommand=barra.set)
        barra.configure(command=self.lienzo.yview)
        barra.pack(side="right", fill="y")
        self.lienzo.pack(fill="both", expand=True)
        self.lista = tk.Frame(self.lienzo, bg=SUPERFICIE)
        hueco = self.lienzo.create_window(0, 0, window=self.lista, anchor="nw")
        self.lista.bind("<Configure>", lambda _e: self.lienzo.configure(
            scrollregion=self.lienzo.bbox("all")))
        self.lienzo.bind("<Configure>", lambda e: (
            self.lienzo.itemconfigure(hueco, width=e.width), self._recortar_textos(e.width)))
        for evento in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            raiz.bind_all(evento, self._rueda, add=True)
        for titulo in (self.t_terminal, self.t_comandos, self.t_root):
            Fuego(fondo, titulo)
        FuegoAbajo(fondo)
        fondo.animada = self.ajustes.get("animaciones", True) is not False
        self.terminal.al_menu = self._opcion_animaciones
        fondo.bind("<ButtonRelease-3>", self._menu_fondo)
        fondo.bind("<Configure>", lambda _e: self._colocar())
        self.caja_root.bind("<Configure>", self._cambia_root)
        fondo.bind("<Motion>", lambda e: fondo.configure(
            cursor="sb_h_double_arrow" if self._en_hueco(e) else ""))
        fondo.bind("<ButtonPress-1>", self._agarrar)
        fondo.bind("<B1-Motion>", self._arrastrar)
        fondo.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_agarre", None))

        self.ia = PanelIA(raiz, lambda: self.terminal.texto.focus_force(),
                          self._hacer_sitio)
        self._espera_repintar, self._tamano = None, None
        raiz.bind("<Configure>", self._al_redimensionar, add=True)
        raiz.bind_all("<ButtonPress-1>", self._recuperar_teclado, add=True)

        self.pintar_lista()
        self.terminal.enfocar()
        self._vigilar()
        if not _ruta_acceso().exists() and self.ajustes.get("ofrecer_acceso", True):
            raiz.after(300, self._ofrecer_acceso)

    def _hacer_sitio(self, pixeles):
        self.sitio_ia = pixeles
        self._colocar()

    def _colocar(self):
        """Pone los paneles sobre la red."""
        m, fondo = self.MARGEN, self.fondo
        ancho, alto = fondo.winfo_width(), fondo.winfo_height()
        if ancho < 50 or alto < 50:
            return
        derecha = ancho - m - self.sitio_ia
        lista = max(self.MIN_LISTA, min(self.ancho_lista, derecha - 2 * m - self.MIN_TERMINAL))
        x_lista = derecha - lista
        fin_terminal = x_lista - m
        alto_boton = self.boton_nuevo.winfo_reqheight()
        alto_titulo = self.t_terminal.winfo_reqheight()
        y, abajo = self.ARRIBA + alto_titulo + self.BAJO_TITULO, alto - self.ABAJO
        medio = self.ARRIBA + alto_titulo // 2
        y_boton = medio - alto_boton // 2
        alto_root = self.caja_root.winfo_reqheight()
        y_root = abajo - alto_root
        y_t_root = y_root - self.BAJO_ROOT - self.t_root.winfo_reqheight()

        paneles = []

        def poner(w, x1, y1, x2, y2):
            w.place(x=x1, y=y1, width=max(1, x2 - x1), height=max(1, y2 - y1))
            paneles.append((x1, y1, x2, y2))

        def botones(x, *cuales):
            for b in cuales:
                poner(b, x - b.winfo_reqwidth(), y_boton, x, y_boton + alto_boton)
                x -= b.winfo_reqwidth() + 8
            return x
        poner(self.terminal, m, y, fin_terminal, abajo)
        poner(self.caja_lista, x_lista, y, derecha, y_t_root - m)
        poner(self.caja_root, x_lista, y_root, derecha, abajo)
        botones(derecha, self.boton_ia, self.boton_nuevo)
        if self.falta_acceso:
            libre = botones(fin_terminal, self.boton_limpiar, self.boton_menu)
        else:
            self.boton_menu.place_forget()
            libre = botones(fin_terminal, self.boton_limpiar)
        self.hueco = fin_terminal, x_lista, y
        for titulo, x, arriba in ((self.t_terminal, m, self.ARRIBA), (self.t_comandos, x_lista, self.ARRIBA),
                                  (self.t_root, x_lista, y_t_root)):
            poner(titulo, x, arriba, x + titulo.winfo_reqwidth(), arriba + titulo.winfo_reqheight())
        self.sitio_marca = (x_lista + self.t_root.winfo_reqwidth() + 10,
                            y_t_root + self.t_root.winfo_reqheight() // 2)
        if self.marca_root.winfo_manager():
            self._poner_marca()
        x_estado = m + self.t_terminal.winfo_reqwidth() + 14
        if self.uso_puesto:
            alto_chats = self.boton_chats.winfo_reqheight()
            y_chats = abajo + (self.ABAJO - alto_chats) // 2
            poner(self.boton_chats, m, y_chats, m + self.boton_chats.winfo_reqwidth(), y_chats + alto_chats)
            hueco = libre - x_estado
            estado = self.f_estado.measure(self._texto_estado) + 32 if self._texto_estado else 0
            largo = min(hueco, max(self.uso.minimo(), min(self.uso.MAXIMO, hueco - estado)))
            medio_alto = self.uso.winfo_reqheight() // 2
            poner(self.uso, libre - largo, medio - medio_alto, libre, medio + medio_alto)
            libre -= largo + 14
        else:
            self.uso.place_forget()
            self.boton_chats.place_forget()
        self._sitio_estado = x_estado, medio, libre - x_estado
        self._escribir_estado()
        fondo.tapar(paneles)

    def _escribir_estado(self):
        x, y, ancho = self._sitio_estado
        if not self._texto_estado or ancho < 60:
            self.estado.place_forget()
            return
        self.estado.configure(text=recortar(self._texto_estado, self.f_estado, ancho - 16))
        self.estado.place(x=x, y=y, anchor="w")

    def _cambia_root(self, _e):
        if self.caja_root.winfo_reqheight() != self.caja_root.winfo_height():
            self._colocar()

    def _en_hueco(self, e):
        izquierda, derecha, y = self.hueco
        return izquierda <= e.x < derecha and e.y >= y

    def _agarrar(self, e):
        self._agarre = self.hueco[1] if self._en_hueco(e) else None
        self._desde = e.x

    def _arrastrar(self, e):
        """Tirando del hueco entre los paneles se reparte el ancho."""
        if self._agarre is None:
            return
        derecha = self.fondo.winfo_width() - self.MARGEN - self.sitio_ia
        ancho = derecha - (self._agarre + e.x - self._desde)
        tope = derecha - 2 * self.MARGEN - self.MIN_TERMINAL
        self.ancho_lista = max(self.MIN_LISTA, min(ancho, tope))
        self._colocar()

    def _al_redimensionar(self, e):
        """En Wayland, al maximizar, Tk mueve las cosas de sitio sin volver a pintarlas."""
        if e.widget is not self.raiz or (e.width, e.height) == self._tamano:
            return
        self._tamano = e.width, e.height
        if self._espera_repintar:
            self.raiz.after_cancel(self._espera_repintar)
        self._espera_repintar = self.raiz.after(80, repintar, self.raiz)

    def alternar_ia(self):
        self.ia.alternar()
        self.boton_ia.cambiar("IA", "principal" if self.ia.abierto else "normal")

    def _recuperar_teclado(self, _e):
        """Un clic en KERMINAL cuando el teclado lo tenía la web: vuelve a donde se ha pulsado."""
        if self.ia.con_teclado:
            self.ia.con_teclado = False
            self.raiz.after_idle(lambda: (self.raiz.focus_lastfor() or self.terminal.texto).focus_force())

    def _ofrecer_acceso(self):
        if _ruta_acceso().exists():
            return
        if messagebox.askyesno("KERMINAL", "¿Añadir KERMINAL al menú de aplicaciones?",
                               detail="También puedes hacerlo más tarde con el botón «Añadir al menú».",
                               parent=self.raiz):
            self._crear_acceso()
            return
        self._ajustar("ofrecer_acceso", False)

    def _ajustar(self, nombre, valor):
        self.ajustes[nombre] = valor
        try:
            guardar_ajustes(self.ajustes)
        except OSError as error:
            messagebox.showwarning("KERMINAL", f"No se pudo guardar tu preferencia.\n{error}",
                                   parent=self.raiz)

    def _opcion_animaciones(self, m):
        encendidas = self.fondo.animada
        m.add_command(label="Apagar animaciones" if encendidas else "Encender animaciones",
                      command=lambda: self.animaciones(not encendidas))

    def _menu_fondo(self, e):
        m = menu(self.raiz)
        self._opcion_animaciones(m)
        m.tk_popup(e.x_root, e.y_root)

    def animaciones(self, encendidas):
        self.fondo.animada = encendidas
        self._ajustar("animaciones", encendidas)

    def _crear_acceso(self):
        try:
            instalar_acceso()
        except (OSError, ValueError) as error:
            messagebox.showerror("KERMINAL", f"No se pudo crear el acceso.\n{error}",
                                 parent=self.raiz)
            return
        self.falta_acceso = False
        self._colocar()

    def _caja_root(self, padre):
        caja = tk.Frame(padre, bg=SUPERFICIE, highlightthickness=1, highlightbackground=BORDE)
        self.marca_root = etiqueta(padre, "ROOT", bg=ROJO, fg="#ffffff",
                                   font=(FUENTE, 8, "bold"), padx=6, pady=1)
        self.boton_root = Boton(caja, "", self.superusuario, "principal", pady=4)
        self.boton_root.pack(fill="x", padx=6, pady=6)
        return caja

    def _poner_marca(self):
        self.marca_root.place(x=self.sitio_marca[0], y=self.sitio_marca[1], anchor="w")

    def _pintar_root(self, estado):
        if estado == "si":
            self._poner_marca()
            self.boton_root.cambiar("Salir de superusuario", "parar")
        elif estado == "entrando":
            self.marca_root.place_forget()
            self.boton_root.cambiar("Entrando…", "apagado")
        else:
            self.marca_root.place_forget()
            self.boton_root.cambiar("Entrar como superusuario", "principal")

    def superusuario(self):
        s = self.terminal.sesion
        if not s:
            return
        s.vigilar()
        estado = s.estado_root()
        if estado == "entrando":
            return
        if s.ocupada:
            que = "salir" if estado == "si" else "entrar como superusuario"
            messagebox.showinfo("SUPERUSUARIO", "Hay algo en marcha en la terminal. Espera a "
                                f"que acabe (o páralo) para {que}.", parent=self.raiz)
            return
        if estado == "si":
            s.salir_root()
            self.terminal.enfocar()
        else:
            if not shutil.which("sudo", path=_entorno_terminal().get("PATH")):
                messagebox.showerror("SUPERUSUARIO", "No se encontró sudo.", parent=self.raiz)
                return
            if messagebox.askokcancel(
                    "SUPERUSUARIO", "¿Abrir una sesión como root? Los comandos de esta "
                    "terminal tendrán permisos de administrador.\n\nSi sudo te pide la "
                    "contraseña, escríbela en la terminal.", parent=self.raiz):
                s.vigilar()
                if not s.ocupada and s.estado_root() == "no":
                    s.entrar_root()
                    self._vigilar_ya()
                    self.terminal.enfocar()

    def pintar_lista(self):
        for w in self.lista.winfo_children():
            w.destroy()
        self.botones.clear()
        self.textos.clear()
        self.marcas.clear()
        if not self.comandos:
            etiqueta(self.lista, "No hay comandos.\nPulsa «+ Nuevo» para añadir uno.",
                     bg=SUPERFICIE, justify="center").pack(pady=40)
        for i, c in enumerate(self.comandos):
            if i:
                tk.Frame(self.lista, bg=BORDE, height=1).pack(fill="x", padx=10)
            fila = tk.Frame(self.lista, bg=SUPERFICIE)
            fila.pack(fill="x", padx=10, pady=8)

            boton = Boton(fila, "", lambda c=c: self.pulsar(c), width=2, padx=6, pady=5)
            boton.pack(side="left", padx=(0, 10))
            self.botones[id(c)] = boton

            mas = Boton(fila, "⋯", None, padx=8, pady=5)
            mas.comando = lambda c=c, m=mas: self.menu_de(
                c, m.winfo_rootx(), m.winfo_rooty() + m.winfo_height())
            mas.pack(side="right")

            marca = self.marcas[c["id"]] = etiqueta(fila, "", bg=SUPERFICIE, font=(FUENTE, 9, "bold"))
            marca.pack(side="right", padx=(0, 8))
            self._pintar_marca(c)

            textos = tk.Frame(fila, bg=SUPERFICIE)
            textos.pack(side="left", fill="x", expand=True)
            nombre = etiqueta(textos, c["nombre"], bg=SUPERFICIE, fg=TEXTO, font=self.f_nombre,
                              anchor="w")
            nombre.pack(anchor="w")
            resumen = etiqueta(textos, " ⏎ ".join(c["comando"].strip().splitlines()),
                               bg=SUPERFICIE, font=self.f_mono, anchor="w")
            resumen.pack(anchor="w")
            self.textos += [(nombre, c["nombre"], self.f_nombre, marca),
                            (resumen, resumen.cget("text"), self.f_mono, marca)]

            for w in (fila, textos, nombre, resumen, marca):
                w.bind("<ButtonRelease-3>", lambda e, c=c: self.menu_de(c, e.x_root, e.y_root))
                w.bind("<Double-Button-1>", lambda _e, c=c: self.dialogo(c))
            self._iluminar(fila, (fila, textos, nombre, resumen, marca))
        self._poner_botones()
        self._recortar_textos(self.lienzo.winfo_width())

    @staticmethod
    def _iluminar(fila, piezas):
        """La fila del comando se aclara al pasar el ratón."""
        ahora, parar = [SUPERFICIE], [None]

        def poner(color):
            ahora[0] = color
            for w in piezas:
                w.configure(bg=color)

        def ir(hasta):
            if parar[0]:
                parar[0]()
            desde = ahora[0]
            parar[0] = animar(fila, 140, lambda p: poner(mezclar(desde, hasta, p)))
        clara = mezclar(SUPERFICIE, SUPERFICIE2, 0.7)

        def dentro():
            x, y = fila.winfo_pointerxy()
            return (0 <= x - fila.winfo_rootx() < fila.winfo_width()
                    and 0 <= y - fila.winfo_rooty() < fila.winfo_height())
        fila.bind("<Enter>", lambda _e: ir(clara))
        # Al pasar a algo de dentro (sus botones) también avisa: solo cuenta salir del todo
        fila.bind("<Leave>", lambda _e: dentro() or ir(SUPERFICIE))

    def _recortar_textos(self, ancho):
        sitio = ancho - 110
        if sitio < 40:
            return
        for etiq, texto, fuente, marca in self.textos:
            ocupa = marca.winfo_reqwidth() + 8 if marca.cget("text") else 0
            etiq.configure(text=recortar(texto, fuente, sitio - ocupa))

    def _pintar_marca(self, c):
        """Cómo acabó la última vez: bien, mal (con el código del primer fallo), parado o, si no se
        puede saber, un interrogante."""
        marca = self.marcas.get(c["id"])
        if not marca:
            return
        estado, codigo = self.resultados.get(c["id"], ("", None))
        texto, color = {"": ("", GRIS), "bien": ("✓ 0", VERDE), "parado": ("parado", GRIS), "duda": ("?", GRIS),
                        "mal": ("✗" if codigo is None else f"✗ {codigo}", ROJO)}[estado]
        marca.configure(text=texto, fg=color)

    def _poner_resultado(self, c, resultado):
        if resultado is None:
            self.resultados.pop(c["id"], None)
        else:
            self.resultados[c["id"]] = resultado
        self._pintar_marca(c)
        self._recortar_textos(self.lienzo.winfo_width())

    def _poner_botones(self):
        s = self.terminal.sesion
        for c in self.comandos:
            boton = self.botones.get(id(c))
            if not boton:
                continue
            if c is self.en_marcha and s and s.ocupada:
                boton.cambiar("■", "parar")
            else:
                boton.cambiar("▶", "principal")

    def _rueda(self, e):
        if not str(e.widget).startswith(str(self.lienzo)):
            return
        if self.lienzo.yview() == (0.0, 1.0):
            return
        abajo = e.num == 5 or getattr(e, "delta", 0) < 0
        self.lienzo.yview_scroll(1 if abajo else -1, "units")

    def menu_de(self, c, x, y):
        s = self.terminal.sesion
        m = menu(self.raiz)
        parar = c is self.en_marcha and s and s.ocupada
        m.add_command(label="■  Parar" if parar else "▶  Ejecutar", command=lambda: self.pulsar(c))
        m.add_command(label="✎  Editar…", command=lambda: self.dialogo(c))
        i = self.comandos.index(c)
        m.add_command(label="↑  Subir", command=lambda: self.mover(c, -1),
                      state="normal" if i > 0 else "disabled")
        m.add_command(label="↓  Bajar", command=lambda: self.mover(c, 1),
                      state="normal" if i < len(self.comandos) - 1 else "disabled")
        m.add_separator()
        m.add_command(label="🗑  Borrar", command=lambda: self.borrar(c))
        m.tk_popup(x, y)

    def mover(self, c, paso):
        i = self.comandos.index(c)
        j = i + paso
        self.comandos[i], self.comandos[j] = self.comandos[j], self.comandos[i]
        self.base.ordenar(self.comandos)
        self.pintar_lista()

    def borrar(self, c):
        if not messagebox.askyesno("BORRAR", f"¿Borrar «{c['nombre']}» de la lista?",
                                   parent=self.raiz):
            return
        if c is self.en_marcha:
            self.en_marcha = None
        self.resultados.pop(c["id"], None)
        self.base.borrar(c)
        self.comandos.remove(c)
        self.pintar_lista()

    def nuevo(self):
        self.dialogo(None)

    def dialogo(self, c):
        v = tk.Toplevel(self.raiz, bg=FONDO)
        aparecer(v)
        v.title("EDITAR COMANDO" if c else "NUEVO COMANDO")
        v.transient(self.raiz)
        nombre = tk.StringVar(value=c["nombre"] if c else "")

        marco = tk.Frame(v, bg=FONDO)
        marco.pack(fill="both", expand=True, padx=18, pady=16)
        etiqueta(marco, "Nombre").pack(anchor="w")
        campo = tk.Entry(marco, textvariable=nombre, bg=SUPERFICIE2, fg=TEXTO,
                         insertbackground=TEXTO, relief="flat", font=(FUENTE, 11),
                         highlightthickness=1, highlightbackground=BORDE, highlightcolor=ACENTO)
        campo.pack(fill="x", pady=(4, 12), ipady=4)

        etiqueta(marco, "Comando: lo que escribirías en la terminal (puede tener varias líneas)"
                 ).pack(anchor="w")
        texto = tk.Text(marco, height=5, width=64, bg=SUPERFICIE2, fg=TEXTO,
                        insertbackground=TEXTO, relief="flat", font=(MONO, 10), wrap="word",
                        highlightthickness=1, highlightbackground=BORDE, highlightcolor=ACENTO,
                        padx=8, pady=6, undo=True)
        texto.pack(fill="both", expand=True, pady=(4, 6))
        if c:
            texto.insert("1.0", c["comando"])
        etiqueta(marco, "Se ejecuta en la terminal de la izquierda: si pide algo (como la "
                        "contraseña de sudo), se escribe allí.", font=(FUENTE, 9)
                 ).pack(anchor="w")
        aviso = etiqueta(marco, "", fg=ROJO)
        aviso.pack(anchor="w", pady=(6, 0))

        def aceptar():
            datos = {"nombre": nombre.get().strip(), "comando": texto.get("1.0", "end").strip()}
            if not datos["nombre"] or not datos["comando"]:
                aviso.configure(text="Falta el nombre o el comando.")
                return
            if c is None:
                self.comandos.append(self.base.nuevo(datos["nombre"], datos["comando"]))
            elif c in self.comandos:
                if c["comando"] != datos["comando"]:
                    self.resultados.pop(c["id"], None)
                c.update(datos)
                self.base.cambiar(c)
            self.pintar_lista()
            v.destroy()

        botones = tk.Frame(marco, bg=FONDO)
        botones.pack(fill="x", pady=(4, 0))
        Boton(botones, "Guardar", aceptar, "principal").pack(side="right")
        Boton(botones, "Cancelar", v.destroy).pack(side="right", padx=(0, 8))
        etiqueta(botones, "Ctrl+Intro para guardar", font=(FUENTE, 8)).pack(side="left")

        v.bind("<Escape>", lambda _e: v.destroy())
        v.bind("<Control-Return>", lambda _e: aceptar() or "break")
        campo.bind("<Return>", lambda _e: texto.focus_set())
        campo.focus_set()

    def ejecutar_al_abrir(self, nombre, hasta=None):
        """Pulsa el comando con ese nombre en cuanto la shell esté lista."""
        c = next((c for c in self.comandos if c["nombre"] == nombre), None)
        if c is None:
            messagebox.showinfo("KERMINAL", f"No hay ningún comando que se llame «{nombre}».", parent=self.raiz)
            return
        hasta = hasta or time.monotonic() + 5  # hay shells que no avisan
        s = self.terminal.sesion
        lista = s and s.avisa and (2004 << 5) in s.pantalla.mode
        if lista or time.monotonic() > hasta:
            self.pulsar(c)
        else:
            self.raiz.after(50, self.ejecutar_al_abrir, nombre, hasta)

    def pulsar(self, c):
        s = self.terminal.sesion
        if not s:
            return
        s.vigilar()
        if c is self.en_marcha and s.ocupada:
            s.parar()
            self.terminal.enfocar()
            return
        if s.ocupada:
            que = (f"«{self.en_marcha['nombre']}»" if self.en_marcha in self.comandos
                   else "otra cosa")
            messagebox.showinfo("TERMINAL OCUPADA", f"En la terminal está en marcha {que}. Espera a "
                                "que termine o páralo.", parent=self.raiz)
            return
        self._poner_resultado(c, None)
        self.probando = c, s
        s.ejecutar_y_mirar(c["comando"])
        self.en_marcha = c
        self._gracia = time.monotonic() + 1
        s.ocupada = True
        self._poner_botones()
        self.terminal.enfocar()

    def _mirar_resultado(self, s):
        c, suya = self.probando
        resultado = suya.recoger() if suya is s else ("duda", None)  # si no, se ha cerrado la shell
        if resultado:
            self.probando = None
        elif not s.ocupada and time.monotonic() > self._gracia + 1:
            resultado = "duda", None  # no hay aviso; si llega más tarde, se corrige
            if s.prueba is None:
                self.probando = None
        if resultado and c in self.comandos and self.resultados.get(c["id"]) != resultado:
            self._poner_resultado(c, resultado)

    def abrir_chats(self):
        """Las conversaciones anteriores de Claude Code (ver Sesion.abrir_conversaciones)."""
        s = self.terminal.sesion
        self.terminal.enfocar()
        if not s or self._abriendo_chats:
            return
        pasos = s.abrir_conversaciones()

        def seguir():
            self._abriendo_chats = s is self.terminal.sesion and next(pasos, self) is None
            if self._abriendo_chats:
                self.raiz.after(s.PASO_CHATS, seguir)
        seguir()

    def _vigilar_ya(self):
        s = self.terminal.sesion
        if s:
            s.vigilar()
            if not s.ocupada and time.monotonic() > self._gracia:
                self.en_marcha = None
            if self.probando:
                self._mirar_resultado(s)
        self._pintar_estado()
        if self.uso.vigilar(s) != self.uso_puesto:
            self.uso_puesto = not self.uso_puesto
            self._colocar()

    def _vigilar(self):
        self._vigilar_ya()
        self.raiz.after(400, self._vigilar)

    def _pintar_estado(self):
        s = self.terminal.sesion
        root = s.estado_root() if s else "no"
        if not s:
            texto, color = (("no se pudo abrir la shell", ROJO) if self.terminal.fallo
                            else ("abriendo…", GRIS))
        elif self.en_marcha in self.comandos and s.ocupada:
            texto, color = f"en marcha: {self.en_marcha['nombre']}", ACENTO_HOVER
        elif s.ocupada and root != "si":
            texto, color = "algo en marcha", ACENTO_HOVER
        else:
            texto, color = "", GRIS
        if root == "si":
            if texto:
                texto += "  ·  "
            texto += "como superusuario (root)"
            color = ROJO
        estado = (texto, color, root, id(self.en_marcha), s and s.ocupada)
        if estado == self._estado:
            return
        self._estado = estado
        self._texto_estado = texto
        self.estado.configure(fg=color)
        if self.uso_puesto:  # se reparten el hueco
            self._colocar()
        else:
            self._escribir_estado()
        self._pintar_root(root)
        self._poner_botones()

    def cerrar(self):
        s = self.terminal.sesion
        if s:
            s.vigilar()
        if s and s.ocupada and not messagebox.askyesno(
                "CERRAR", "Hay algo en marcha en la terminal.\nSi cierras, se para. "
                          "¿Cerrar igualmente?", parent=self.raiz):
            return
        self.ia.cerrar()
        self.terminal.cerrar()
        self.base.cerrar()
        self.raiz.destroy()


def _recurso(nombre):
    if getattr(__loader__, "archive", None):
        return __loader__.get_data(nombre)
    return Path(__file__).with_name(nombre).read_bytes()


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
        orden = [Path(sys.executable).resolve()]
    else:
        archivo = Path(getattr(__loader__, "archive", __file__)).resolve()
        orden = [Path(sys.executable), "-B", archivo]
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


def elegir_mono():
    """Devuelve una fuente monoespaciada instalada: Tk cambia en silencio a otra
    (a veces proporcional) si la pedida no existe, y eso rompe las columnas."""
    instaladas = {f.lower() for f in tkfont.families()}
    for familia in (MONO, *MONOS_ALTERNATIVAS):
        if familia.lower() in instaladas and tkfont.Font(family=familia, size=10).metrics("fixed"):
            return familia
    return tkfont.nametofont("TkFixedFont").actual("family")


def main():
    global MONO
    raiz = tk.Tk(className="kerminal")
    MONO = elegir_mono()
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
