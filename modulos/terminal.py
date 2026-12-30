"""La terminal que se ve: dibuja la pantalla de una Sesion y le pasa las teclas."""
import re
import time
import tkinter as tk
import tkinter.font as tkfont

from . import comun
from .comun import (
    ACENTO, ACENTO_HOVER, BORDE, COLORES_TERMINAL, FONDO_TERMINAL, GRIS, MAX_ESTILOS, MAX_HISTORIAL, SHELL,
    SUPERFICIE2, TEXTO
)
from .sesion import Sesion
from .widgets import menu

FLECHAS = {"Up": "A", "Down": "B", "Right": "C", "Left": "D", "Home": "H", "End": "F",
           "KP_Up": "A", "KP_Down": "B", "KP_Right": "C", "KP_Left": "D",
           "KP_Home": "H", "KP_End": "F"}
TECLAS_TILDE = {"Insert": "2", "Delete": "3", "Prior": "5", "Next": "6",
                "KP_Insert": "2", "KP_Delete": "3", "KP_Prior": "5", "KP_Next": "6",
                "F5": "15", "F6": "17", "F7": "18", "F8": "19", "F9": "20", "F10": "21",
                "F11": "23", "F12": "24"}
TECLAS_F = {"F1": "P", "F2": "Q", "F3": "R", "F4": "S"}
ZOOM = {"plus": 1, "equal": 1, "KP_Add": 1, "minus": -1, "KP_Subtract": -1, "0": 0, "KP_0": 0}  # con Ctrl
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
            family=comun.MONO, size=self._letra_valida(letra), weight="bold" if negrita else "normal",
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
