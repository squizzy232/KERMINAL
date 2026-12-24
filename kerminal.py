import codecs
import copy
import ctypes
import fcntl
import json
import os
import pwd
import queue
import re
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


BASE = AQUI / "comandos.db"
AJUSTES = AQUI / "ajustes.json"
PERFIL_IA = AQUI / "perfil-ia"  # las sesiones de las IA (ver ia.py)
SHELL = pwd.getpwuid(os.getuid()).pw_shell or "/bin/bash"
SHELLS = {Path(SHELL).name[:15], "fish", "bash", "zsh", "sh", "dash"}

MAX_HISTORIAL = 5000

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

    def __init__(self, contestar):
        self.contestar = contestar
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
            return m.group(0) if codigo in ("0", "2") else ""
        return ""


class Pantalla(pyte.Screen):

    ALTERNATIVA = {47, 1047, 1049}

    def __init__(self, columnas, filas, contestar):
        self.contestar = contestar
        self.subidas = []
        self.borrar_historial = False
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


class Sesion:

    def __init__(self, filas, columnas):
        self.pantalla = Pantalla(columnas, filas, self.escribir)
        self.flujo = pyte.Stream(self.pantalla)
        self.filtro = Filtro(self.escribir)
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
        orden = ["setsid", "-c", SHELL]
        if Path(SHELL).name == "fish":
            orden.extend(["-C", "function fish_greeting; end"])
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
        except OSError:
            datos = b""
        if not datos:
            return False
        texto = self.filtro(self.decodificar.decode(datos))
        try:
            self.flujo.feed(texto)
        except Exception:
            pass
        return True

    def escribir(self, texto):
        if self.maestro is None:
            return
        datos = texto.encode()
        try:
            while datos:
                datos = datos[os.write(self.maestro, datos):]
        except OSError:
            pass

    def ejecutar(self, comando):
        if (2004 << 5) in self.pantalla.mode:
            comando = f"\x1b[200~{comando}\x1b[201~"
        else:
            comando = comando.replace("\n", "\r")
        self.escribir("\x05\x15" + comando + "\r")

    def parar(self):
        self.escribir("\x03")

    def cerrar(self):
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
NORMAL = ("default", "default", False, False, False, False, False)


class Terminal(tk.Frame):

    def __init__(self, padre):
        super().__init__(padre, bg=FONDO_TERMINAL, highlightthickness=1,
                         highlightbackground=BORDE)
        self.fuentes = {(negrita, cursiva): tkfont.Font(
            family=MONO, size=10, weight="bold" if negrita else "normal",
            slant="italic" if cursiva else "roman")
            for negrita in (False, True) for cursiva in (False, True)}
        fuente = self.fuentes[False, False]
        self.ancho_celda = fuente.measure("M")
        self.alto_celda = fuente.metrics("linespace")

        barra = tk.Scrollbar(self, orient="vertical", bg=SUPERFICIE2, troughcolor=FONDO_TERMINAL,
                             activebackground=BORDE, bd=0, highlightthickness=0, relief="flat")
        self.texto = tk.Text(self, bg=FONDO_TERMINAL, fg=TEXTO, font=fuente, relief="flat",
                             bd=0, highlightthickness=0, padx=8, pady=6, wrap="none",
                             state="disabled", cursor="xterm", insertwidth=0,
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
        t.bind("<Configure>", self._al_cambiar_tamano)
        t.bind("<FocusIn>", lambda _e: t.tag_configure("cursor", background=ACENTO_HOVER))
        t.bind("<FocusOut>", lambda _e: t.tag_configure("cursor", background=BORDE))

        self.sesion = None
        self.fallo = False
        self.historial = 0
        self.filas_texto = 1
        self._cursor_ant = None
        self._estilos = {}
        self._pintar_pendiente = False
        self._ajuste_pendiente = None

    def _arrancar(self, filas, columnas):
        self.sesion = Sesion(filas, columnas)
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

    def _al_leer(self, _fd, _mascara):
        if not self.sesion.leer():
            self._terminada()
            return
        if not self._pintar_pendiente:
            self._pintar_pendiente = True
            self.after(12, self._pintar)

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
        t.configure(state="normal")
        t.insert(f"{self.historial + 1}.0", texto + "\n", "nota")
        self.historial += 1
        t.configure(state="disabled")
        t.yview_moveto(1.0)

    def _pintar(self):
        self._pintar_pendiente = False
        if not self.sesion:
            return
        p = self.sesion.pantalla
        t = self.texto
        abajo = t.yview()[1] >= 0.999
        t.configure(state="normal")

        if p.borrar_historial:
            p.borrar_historial = False
            if self.historial:
                t.delete("1.0", f"{self.historial + 1}.0")
                self.historial = 0
        for linea in p.subidas:
            t.insert(f"{self.historial + 1}.0", *self._trozos(linea, None), "\n")
            self.historial += 1
        p.subidas.clear()
        if self.historial > MAX_HISTORIAL:
            sobran = self.historial - MAX_HISTORIAL
            t.delete("1.0", f"{sobran + 1}.0")
            self.historial -= sobran

        if self.filas_texto != p.lines:
            t.delete(f"{self.historial + 1}.0", "end-1c")
            t.insert(f"{self.historial + 1}.0", "\n" * (p.lines - 1))
            self.filas_texto = p.lines
            p.dirty.update(range(p.lines))

        c = p.cursor
        cursor = None if c.hidden else (c.y, min(c.x, p.columns - 1))
        if cursor != self._cursor_ant:
            for pos in (cursor, self._cursor_ant):
                if pos:
                    p.dirty.add(pos[0])
            self._cursor_ant = cursor

        for y in sorted(p.dirty):
            if y >= p.lines:
                continue
            n = self.historial + 1 + y
            t.delete(f"{n}.0", f"{n}.end")
            trozos = self._trozos(p.buffer[y], cursor[1] if cursor and cursor[0] == y else None)
            if trozos:
                t.insert(f"{n}.0", *trozos)
        p.dirty.clear()

        t.configure(state="disabled")
        if abajo:
            t.yview_moveto(1.0)

    def _trozos(self, linea, cursor_x):
        ancho = max(self.sesion.pantalla.columns, max(linea.keys(), default=-1) + 1)
        defecto = self.sesion.pantalla.default_char
        celdas = [linea[x] for x in range(ancho)]
        fin = ancho
        while fin and celdas[fin - 1] == defecto:
            fin -= 1
        if cursor_x is not None:
            fin = max(fin, cursor_x + 1)
        trozos, letras, actuales = [], [], None
        for x in range(fin):
            celda = celdas[x]
            tags = self._estilo(celda)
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
            nombre = f"estilo{len(self._estilos)}"
            letra, fondo = self._color(celda.fg, TEXTO), self._color(celda.bg, "")
            if celda.reverse:
                letra, fondo = fondo or FONDO_TERMINAL, letra
            self.texto.tag_configure(nombre, foreground=letra, background=fondo,
                                     font=self.fuentes[celda.bold, celda.italics],
                                     underline=celda.underscore,
                                     overstrike=celda.strikethrough)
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
        elif e.char:
            datos = ("\x1b" if alt else "") + e.char
        else:
            return "break"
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
        texto = texto.replace("\r\n", "\n").replace("\n", "\r")
        if (2004 << 5) in self.sesion.pantalla.mode:
            texto = f"\x1b[200~{texto}\x1b[201~"
        self.sesion.escribir(texto)
        self.texto.focus_set()
        self.texto.yview_moveto(1.0)

    def _menu(self, e):
        m = menu(self)
        m.add_command(label="Copiar   (Ctrl+Mayús+C)", command=self._copiar)
        m.add_command(label="Pegar   (Ctrl+Mayús+V)", command=lambda: self._pegar("CLIPBOARD"))
        m.add_separator()
        m.add_command(label="Limpiar", command=self.limpiar)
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


class App:
    def __init__(self, raiz):
        self.raiz = raiz
        self.base = Base(BASE)
        self.comandos = self.base.lista()
        self.ajustes = cargar_ajustes()
        self.en_marcha = None
        self._gracia = 0
        self.botones = {}
        self.textos = []
        self._estado = None

        raiz.title("KERMINAL")
        raiz.configure(bg=FONDO)
        raiz.geometry("1180x700")
        raiz.minsize(760, 420)
        raiz.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.f_mono = tkfont.Font(family=MONO, size=9)
        self.f_nombre = tkfont.Font(family=FUENTE, size=11, weight="bold")

        fuera = tk.Frame(raiz, bg=FONDO)
        fuera.pack(fill="both", expand=True, padx=16, pady=14)
        partes = tk.PanedWindow(fuera, orient="horizontal", bg=FONDO, bd=0, sashwidth=10,
                                sashrelief="flat", sashcursor="sb_h_double_arrow")
        partes.pack(side="left", fill="both", expand=True)

        izquierda = tk.Frame(partes, bg=FONDO)
        cabecera = tk.Frame(izquierda, bg=FONDO)
        cabecera.pack(fill="x", pady=(0, 8))
        etiqueta(cabecera, "TERMINAL", fg=TEXTO, font=(FUENTE, 15, "bold")).pack(side="left")
        self.estado = etiqueta(cabecera, "", font=(FUENTE, 10))
        self.estado.pack(side="left", padx=(12, 0), pady=(4, 0))
        Boton(cabecera, "Limpiar", lambda: self.terminal.limpiar(),
              padx=10, pady=4).pack(side="right")
        self.boton_menu = Boton(cabecera, "Añadir al menú", self._crear_acceso, padx=10, pady=4)
        if not _ruta_acceso().exists():
            self.boton_menu.pack(side="right", padx=(0, 8))
        self.terminal = Terminal(izquierda)
        self.terminal.pack(fill="both", expand=True)
        partes.add(izquierda, minsize=400, stretch="always")

        derecha = tk.Frame(partes, bg=FONDO)
        arriba = tk.Frame(derecha, bg=FONDO)
        arriba.pack(fill="x", pady=(0, 8))
        etiqueta(arriba, "COMANDOS", fg=TEXTO, font=(FUENTE, 15, "bold")).pack(side="left")
        self.boton_ia = Boton(arriba, "IA", self.alternar_ia, pady=4)
        self.boton_ia.pack(side="right")
        Boton(arriba, "+ Nuevo", self.nuevo, "principal", pady=4).pack(side="right", padx=(0, 8))

        self._caja_root(derecha)

        caja = tk.Frame(derecha, bg=SUPERFICIE, highlightthickness=1, highlightbackground=BORDE)
        caja.pack(fill="both", expand=True)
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
        partes.add(derecha, minsize=260, width=330, stretch="never")

        self.ia = PanelIA(raiz, lambda: self.terminal.texto.focus_force(),
                          lambda n: fuera.pack_configure(padx=(16, 16 + n)))
        self._espera_repintar, self._tamano = None, None
        raiz.bind("<Configure>", self._al_redimensionar, add=True)
        raiz.bind_all("<ButtonPress-1>", self._recuperar_teclado, add=True)

        self.pintar_lista()
        self.terminal.enfocar()
        self._vigilar()
        if not _ruta_acceso().exists() and self.ajustes.get("ofrecer_acceso", True):
            raiz.after(300, self._ofrecer_acceso)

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
        self.ajustes["ofrecer_acceso"] = False
        try:
            guardar_ajustes(self.ajustes)
        except OSError as error:
            messagebox.showwarning("KERMINAL", f"No se pudo guardar tu preferencia.\n{error}",
                                   parent=self.raiz)

    def _crear_acceso(self):
        try:
            instalar_acceso()
        except (OSError, ValueError) as error:
            messagebox.showerror("KERMINAL", f"No se pudo crear el acceso.\n{error}",
                                 parent=self.raiz)
            return
        self.boton_menu.pack_forget()

    def _caja_root(self, padre):
        caja = tk.Frame(padre, bg=SUPERFICIE, highlightthickness=1, highlightbackground=BORDE)
        caja.pack(side="bottom", fill="x", pady=(10, 0))
        dentro = tk.Frame(caja, bg=SUPERFICIE)
        dentro.pack(fill="x", padx=12, pady=10)
        linea = tk.Frame(dentro, bg=SUPERFICIE)
        linea.pack(fill="x")
        etiqueta(linea, "SUPERUSUARIO", bg=SUPERFICIE, fg=TEXTO,
                 font=(FUENTE, 11, "bold")).pack(side="left")
        self.marca_root = etiqueta(linea, "ROOT", bg=ROJO, fg="#ffffff",
                                   font=(FUENTE, 8, "bold"), padx=6, pady=1)
        self.boton_root = Boton(dentro, "", self.superusuario, "principal")
        self.boton_root.pack(fill="x", pady=(8, 0))

    def _pintar_root(self, estado):
        if estado == "si":
            self.marca_root.pack(side="left", padx=(8, 0))
            self.boton_root.cambiar("Salir de superusuario", "parar")
        elif estado == "entrando":
            self.marca_root.pack_forget()
            self.boton_root.cambiar("Entrando…", "apagado")
        else:
            self.marca_root.pack_forget()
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

            textos = tk.Frame(fila, bg=SUPERFICIE)
            textos.pack(side="left", fill="x", expand=True)
            nombre = etiqueta(textos, c["nombre"], bg=SUPERFICIE, fg=TEXTO, font=self.f_nombre,
                              anchor="w")
            nombre.pack(anchor="w")
            resumen = etiqueta(textos, " ⏎ ".join(c["comando"].strip().splitlines()),
                               bg=SUPERFICIE, font=self.f_mono, anchor="w")
            resumen.pack(anchor="w")
            self.textos += [(nombre, c["nombre"], self.f_nombre),
                            (resumen, resumen.cget("text"), self.f_mono)]

            for w in (fila, textos, nombre, resumen):
                w.bind("<ButtonRelease-3>", lambda e, c=c: self.menu_de(c, e.x_root, e.y_root))
                w.bind("<Double-Button-1>", lambda _e, c=c: self.dialogo(c))
            self._iluminar(fila, (fila, textos, nombre, resumen))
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
        for etiq, texto, fuente in self.textos:
            etiq.configure(text=recortar(texto, fuente, sitio))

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
        s.ejecutar(c["comando"])
        self.en_marcha = c
        self._gracia = time.monotonic() + 1
        s.ocupada = True
        self._poner_botones()
        self.terminal.enfocar()

    def _vigilar_ya(self):
        s = self.terminal.sesion
        if s:
            s.vigilar()
            if not s.ocupada and time.monotonic() > self._gracia:
                self.en_marcha = None
        self._pintar_estado()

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
        self.estado.configure(text=texto, fg=color)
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
        App(raiz)
    except (sqlite3.Error, ValueError, KeyError, TypeError, OSError) as error:
        raiz.withdraw()
        messagebox.showerror("KERMINAL", f"No se pudo abrir {BASE}.\n\n{error}")
        return
    raiz.mainloop()


if __name__ == "__main__":
    main()
