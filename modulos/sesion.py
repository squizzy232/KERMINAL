"""La terminal por dentro: la shell, su pantalla y cómo acaban los comandos. No dibuja nada."""
import codecs
import collections
import copy
import fcntl
import os
import re
import secrets
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

import pyte

from .comun import AQUI, FONDO_TERMINAL, SHELL, SHELLS, TEXTO

INICIO_PEGADO, FIN_PEGADO = "\x1b[200~", "\x1b[201~"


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
