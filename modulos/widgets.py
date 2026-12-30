"""Botones, títulos, menús y animaciones."""
import sys
import time
import tkinter as tk

from .comun import ACENTO, COLORES_BOTON, FONDO, FUENTE, GRIS, SUPERFICIE, TEXTO, _recurso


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
