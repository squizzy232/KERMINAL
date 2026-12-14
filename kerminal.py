import codecs
import copy
import fcntl
import json
import os
import pwd
import re
import shlex
import shutil
import sqlite3
import signal
import struct
import subprocess
import sys
import tempfile
import termios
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


CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", ""))
if not CONFIG.is_absolute():
    CONFIG = Path.home() / ".config"
BASE = AQUI / "comandos.db"
AJUSTES = AQUI / "ajustes.json"
SHELL = pwd.getpwuid(os.getuid()).pw_shell or "/bin/bash"
SHELLS = {Path(SHELL).name[:15], "fish", "bash", "zsh", "sh", "dash"}

TERMINALES = {
    "konsole": ["-e"],
    "ptyxis": ["--new-window", "--"],
    "gnome-terminal": ["--"],
    "kgx": ["--"],
    "xfce4-terminal": ["-x"],
    "mate-terminal": ["-x"],
    "qterminal": ["-e"],
    "lxterminal": ["-e"],
    "io.elementary.terminal": ["-x"],
    "deepin-terminal": ["-e"],
    "terminology": ["-e"],
    "tilix": ["-e"],
    "terminator": ["-x"],
    "kitty": [],
    "alacritty": ["-e"],
    "foot": [],
    "wezterm": ["start", "--"],
    "ghostty": ["-e"],
    "rio": ["-e"],
    "sakura": ["-e"],
    "cool-retro-term": ["-e"],
    "urxvt": ["-e"],
    "st": ["-e"],
    "xdg-terminal-exec": [],
    "x-terminal-emulator": ["-e"],
    "xterm": ["-e"],
}
TERMINAL_DEL_ESCRITORIO = {
    "KDE": ["konsole"],
    "GNOME": ["ptyxis", "kgx", "gnome-terminal"],
    "UNITY": ["gnome-terminal"],
    "X-CINNAMON": ["gnome-terminal"],
    "CINNAMON": ["gnome-terminal"],
    "BUDGIE": ["tilix", "gnome-terminal"],
    "XFCE": ["xfce4-terminal"],
    "MATE": ["mate-terminal"],
    "LXQT": ["qterminal"],
    "LXDE": ["lxterminal"],
    "PANTHEON": ["io.elementary.terminal"],
    "DEEPIN": ["deepin-terminal"],
    "ENLIGHTENMENT": ["terminology"],
}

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
    "parar": (ROJO, "#ff6b85"),
    "apagado": (SUPERFICIE2, SUPERFICIE2),
}


class Boton(tk.Label):

    def __init__(self, padre, texto, comando, tipo="normal", **kw):
        super().__init__(padre, text=texto, fg=TEXTO, cursor="hand2",
                         font=(FUENTE, 10, "normal" if tipo == "normal" else "bold"),
                         padx=kw.pop("padx", 14), pady=kw.pop("pady", 7), **kw)
        self.comando = comando
        self.tipo = tipo
        self._pintar()
        self.bind("<Enter>", lambda _e: self._pintar(encima=True))
        self.bind("<Leave>", lambda _e: self._pintar())
        self.bind("<ButtonRelease-1>", self._soltar)

    def _soltar(self, e):
        dentro = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if dentro and self.tipo != "apagado":
            self.comando()

    def _pintar(self, encima=False):
        self.configure(bg=COLORES_BOTON[self.tipo][encima],
                       fg=GRIS if self.tipo == "apagado" else TEXTO,
                       cursor="arrow" if self.tipo == "apagado" else "hand2")

    def cambiar(self, texto, tipo):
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


def _programa(orden):
    try:
        partes = shlex.split(orden)
    except ValueError:
        return None
    return Path(partes[0]).name if partes else None


def _ajuste(archivo, seccion, clave):
    try:
        lineas = archivo.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    dentro = seccion is None
    for linea in lineas:
        linea = linea.strip()
        if linea.startswith("["):
            dentro = linea == f"[{seccion}]"
        elif dentro and (m := re.fullmatch(rf"{clave}(?:\[\$e\])?\s*=\s*(.*)", linea)):
            return m.group(1)
    return None


def _terminal_elegida(escritorios):
    if "KDE" in escritorios:
        return _programa(_ajuste(CONFIG / "kdeglobals", "General", "TerminalApplication") or "")
    if "XFCE" in escritorios:
        valor = _ajuste(CONFIG / "xfce4" / "helpers.rc", None, "TerminalEmulator") or ""
        return None if valor.startswith("custom-") else _programa(valor)
    for escritorio, esquema in (("X-CINNAMON", "org.cinnamon.desktop.default-applications.terminal"),
                                ("CINNAMON", "org.cinnamon.desktop.default-applications.terminal"),
                                ("MATE", "org.mate.applications-terminal")):
        if escritorio in escritorios and shutil.which("gsettings"):
            try:
                r = subprocess.run(["gsettings", "get", esquema, "exec"], capture_output=True,
                                   text=True, timeout=3, env=_entorno_terminal())
            except (OSError, subprocess.TimeoutExpired):
                return None
            return _programa(r.stdout.strip()) if r.returncode == 0 else None
    return None


def _orden_terminales():
    escritorios = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    nombres = [_programa(os.environ.get("TERMINAL", "")), _terminal_elegida(escritorios)]
    if any(CONFIG.glob("*xdg-terminals.list")):
        nombres.append("xdg-terminal-exec")
    for escritorio in escritorios:
        nombres += TERMINAL_DEL_ESCRITORIO.get(escritorio, [])
    nombres += ["xdg-terminal-exec", "x-terminal-emulator", *TERMINALES]
    return [n for n in dict.fromkeys(nombres) if n]


def _guion(comando):
    carpeta = os.environ.get("XDG_RUNTIME_DIR")
    fd, ruta = tempfile.mkstemp(prefix="kerminal-", suffix=".sh",
                                dir=carpeta if carpeta and os.path.isdir(carpeta) else None)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n"
                'rm -f -- "$0"\n'
                'cd "$HOME"\n'
                f"{shlex.quote(SHELL)} -c {shlex.quote(comando)}\n"
                "printf '\\n[Terminado. Pulsa Intro para cerrar]'\n"
                "read _\n")
    os.chmod(ruta, 0o700)
    return ruta


def como_abrir(eleccion):
    try:
        partes = shlex.split(eleccion or "")
    except ValueError:
        return None
    programa = shutil.which(partes[0]) if partes else None
    if not programa:
        return None
    if len(partes) == 1:
        return [programa, *TERMINALES.get(Path(partes[0]).name, ["-e"])]
    return [programa, *partes[1:]]


def terminal_automatica():
    return next((n for n in _orden_terminales() if shutil.which(n)), None)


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


def abrir_en_terminal(comando, eleccion=None):
    for nombre in [eleccion] if eleccion else _orden_terminales():
        orden = como_abrir(nombre)
        if not orden:
            continue
        guion = _guion(comando)
        try:
            subprocess.Popen([*orden, guion], cwd=Path.home(), env=_entorno_terminal(),
                             start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            os.unlink(guion)
            continue
        return Path(orden[0]).name
    return None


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

        partes = tk.PanedWindow(raiz, orient="horizontal", bg=FONDO, bd=0, sashwidth=10,
                                sashrelief="flat", sashcursor="sb_h_double_arrow")
        partes.pack(fill="both", expand=True, padx=16, pady=14)

        izquierda = tk.Frame(partes, bg=FONDO)
        cabecera = tk.Frame(izquierda, bg=FONDO)
        cabecera.pack(fill="x", pady=(0, 8))
        etiqueta(cabecera, "TERMINAL", fg=TEXTO, font=(FUENTE, 15, "bold")).pack(side="left")
        self.estado = etiqueta(cabecera, "", font=(FUENTE, 10))
        self.estado.pack(side="left", padx=(12, 0), pady=(4, 0))
        Boton(cabecera, "Limpiar", lambda: self.terminal.limpiar(),
              padx=10, pady=4).pack(side="right")
        Boton(cabecera, "Ajustes", self.ventana_ajustes,
              padx=10, pady=4).pack(side="right", padx=(0, 8))
        self.terminal = Terminal(izquierda)
        self.terminal.pack(fill="both", expand=True)
        partes.add(izquierda, minsize=400, stretch="always")

        derecha = tk.Frame(partes, bg=FONDO)
        arriba = tk.Frame(derecha, bg=FONDO)
        arriba.pack(fill="x", pady=(0, 8))
        etiqueta(arriba, "COMANDOS", fg=TEXTO, font=(FUENTE, 15, "bold")).pack(side="left")
        Boton(arriba, "+ Nuevo", self.nuevo, "principal", pady=4).pack(side="right")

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

        self.pintar_lista()
        self.terminal.enfocar()
        self._vigilar()
        if not _ruta_acceso().exists() and self.ajustes.get("ofrecer_acceso", True):
            raiz.after(300, self._ofrecer_acceso)

    def _ofrecer_acceso(self):
        if _ruta_acceso().exists():
            return
        if messagebox.askyesno("KERMINAL", "¿Añadir KERMINAL al menú de aplicaciones?",
                               detail="También puedes hacerlo más tarde desde Ajustes.",
                               parent=self.raiz):
            self._crear_acceso(self.raiz)
            return
        self.ajustes["ofrecer_acceso"] = False
        try:
            guardar_ajustes(self.ajustes)
        except OSError as error:
            messagebox.showwarning("KERMINAL", f"No se pudo guardar tu preferencia.\n{error}",
                                   parent=self.raiz)

    def _crear_acceso(self, ventana):
        if _ruta_acceso().exists() and not messagebox.askyesno(
                "KERMINAL", "¿Actualizar el acceso del menú para abrir esta copia de KERMINAL?",
                parent=ventana):
            return
        try:
            instalar_acceso()
        except (OSError, ValueError) as error:
            messagebox.showerror("KERMINAL", f"No se pudo crear el acceso.\n{error}",
                                 parent=ventana)
            return
        if ventana is not self.raiz:
            messagebox.showinfo("KERMINAL", "Acceso al menú actualizado.", parent=ventana)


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
        self._poner_botones()
        self._recortar_textos(self.lienzo.winfo_width())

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

    def abrir_aparte(self, comando):
        eleccion = self.ajustes.get("terminal")
        if abrir_en_terminal(comando, eleccion):
            return
        motivo = (f"No se pudo abrir la terminal elegida («{eleccion}»)." if eleccion
                  else "No encuentro ninguna terminal donde abrirlo.")
        if messagebox.askyesno("TERMINAL APARTE", motivo + "\n\n¿Quieres elegir cuál usar?",
                               parent=self.raiz):
            self.ventana_ajustes()

    def ventana_ajustes(self):
        v = tk.Toplevel(self.raiz, bg=FONDO)
        v.title("AJUSTES")
        v.transient(self.raiz)
        v.resizable(False, False)
        marco = tk.Frame(v, bg=FONDO)
        marco.pack(fill="both", expand=True, padx=20, pady=18)
        etiqueta(marco, "TERMINAL APARTE", fg=TEXTO, font=(FUENTE, 13, "bold")).pack(anchor="w")
        etiqueta(marco, "Se abre cuando la terminal de la izquierda está ocupada y quieres "
                        "ejecutar otra cosa.", justify="left").pack(anchor="w", pady=(2, 10))

        OTRA = "\x00otra"
        instaladas = [n for n in TERMINALES if shutil.which(n)]
        actual = self.ajustes.get("terminal") or ""
        eleccion = tk.StringVar(value=actual if actual in instaladas or not actual else OTRA)
        escrita = tk.StringVar(value=actual if eleccion.get() == OTRA else "")

        def opcion(texto, valor, padre=marco):
            boton = tk.Radiobutton(padre, text=texto, variable=eleccion, value=valor,
                                   bg=FONDO, fg=TEXTO, selectcolor=SUPERFICIE2,
                                   activebackground=FONDO, activeforeground=TEXTO,
                                   highlightthickness=0, bd=0, font=(FUENTE, 10),
                                   cursor="hand2", anchor="w")
            boton.pack(anchor="w", pady=1)
            return boton

        automatica = terminal_automatica()
        opcion(f"Automática  ·  ahora mismo: {automatica or 'no se encuentra ninguna'}", "")
        for nombre in instaladas:
            opcion(nombre, nombre)
        linea = tk.Frame(marco, bg=FONDO)
        linea.pack(fill="x", pady=(2, 0))
        opcion("Otra:", OTRA, padre=linea).pack(side="left")
        campo = tk.Entry(linea, textvariable=escrita, bg=SUPERFICIE2, fg=TEXTO,
                         insertbackground=TEXTO, relief="flat", font=(MONO, 10), width=26,
                         highlightthickness=1, highlightbackground=BORDE, highlightcolor=ACENTO)
        campo.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=3)
        campo.bind("<Key>", lambda _e: eleccion.set(OTRA))
        etiqueta(marco, "Escribe cómo se abre con un comando, lo que va delante de lo que "
                        "tiene que ejecutar\n(por ejemplo «mi-terminal -e»).", font=(FUENTE, 8),
                 justify="left").pack(anchor="w", pady=(4, 0))
        aviso = etiqueta(marco, "", justify="left", wraplength=420)
        aviso.pack(anchor="w", pady=(8, 0))

        def elegida():
            if eleccion.get() != OTRA:
                return eleccion.get() or None, None
            texto = escrita.get().strip()
            if not texto:
                return None, "Escribe cómo se abre tu terminal."
            if not como_abrir(texto):
                return None, f"No encuentro «{_programa(texto) or texto}» instalada."
            return texto, None

        def probar():
            valor, error = elegida()
            if error:
                aviso.configure(text=error, fg=ROJO)
                return
            nombre = abrir_en_terminal("echo; echo '  Si ves esto, esta terminal funciona.'",
                                       valor)
            if nombre:
                aviso.configure(text=f"Abierta {nombre}: si ves el mensaje, funciona. Si no se "
                                     "abre o se cierra sola, prueba con otra.", fg=VERDE)
            else:
                aviso.configure(text="No se pudo abrir.", fg=ROJO)

        def guardar_y_cerrar():
            valor, error = elegida()
            if error:
                aviso.configure(text=error, fg=ROJO)
                return
            if valor:
                self.ajustes["terminal"] = valor
            else:
                self.ajustes.pop("terminal", None)
            try:
                guardar_ajustes(self.ajustes)
            except OSError as error:
                aviso.configure(text=f"No se pudieron guardar los ajustes. {error}", fg=ROJO)
                return
            v.destroy()

        botones = tk.Frame(marco, bg=FONDO)
        botones.pack(fill="x", pady=(12, 0))
        Boton(botones, "Probar", probar).pack(side="left")
        Boton(botones, "Añadir al menú", lambda: self._crear_acceso(v)).pack(side="left", padx=8)
        Boton(botones, "Guardar", guardar_y_cerrar, "principal").pack(side="right")
        Boton(botones, "Cancelar", v.destroy).pack(side="right", padx=(0, 8))
        v.bind("<Escape>", lambda _e: v.destroy())
        v.bind("<Return>", lambda _e: guardar_y_cerrar())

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
            if messagebox.askyesno(
                    "TERMINAL OCUPADA", f"En la terminal está en marcha {que}.\n\n"
                    f"¿Abrir «{c['nombre']}» en una ventana de terminal aparte?",
                    parent=self.raiz):
                self.abrir_aparte(c["comando"])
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
