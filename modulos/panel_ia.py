"""La ventana de ChatGPT, Claude y Gemini, pegada a la principal (ver ia.py)."""
import ctypes
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path

from . import comun
from .comun import ACENTO, ACENTO_HOVER, AQUI, BORDE, FONDO, FUENTE, PERFIL_IA, SUPERFICIE, TEXTO, _recurso
from .datos import _guardar_texto
from .sesion import _entorno_terminal
from .widgets import Boton, animar, etiqueta, mezclar, repintar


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
            return Path(__file__).parent.parent / "ia.py"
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
        etiqueta(centro, detalle, bg=SUPERFICIE, font=(comun.MONO, 9), wraplength=320).pack(pady=(6, 12))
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
