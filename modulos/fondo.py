"""El fondo animado: la red y las llamas."""
import math
import random
import sys
import time
import tkinter as tk

from .comun import FONDO, RED, RED_CENTRO, RED_NEON, _recurso
from .widgets import mezclar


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
