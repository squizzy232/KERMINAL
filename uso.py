"""Las dos barras de /usage: cuánto se lleva gastado de la sesión de 5 horas y de la semana, y
cuánto falta para que se renueven. Son las de KOLMENA, para Tkinter.

Los datos los da el propio programa claude al pedirle «/usage»: no pasa por ningún modelo ni gasta
tokens. El informe (usage_report) está documentado como experimental: si un día cambia, «sin datos».

Este archivo es igual en KERMINAL y en su versión de IBERUS: si lo cambias, cópialo.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from pathlib import Path

CADA = 5 * 60       # segundos entre consultas
SEPARACION = 60     # como mínimo entre dos, si hacen falta antes
VIEJO = 11 * 60     # a partir de aquí se dice de cuándo son
VENTANAS = (("session", "Sesión"), ("weekly_all", "Semana"))
ORDEN = ["-p", "/usage", "--output-format", "stream-json", "--verbose", "--tools", "",
         "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config"]


def leer_informe(salida):
    """{tipo: (porcentaje, cuándo se renueva o None)}, o None si no hay datos que valgan."""
    for linea in salida.splitlines():
        try:
            limites = json.loads(linea)["usage_report"]["rate_limits"]["limits"]
            datos = {}
            for x in limites:
                if x["kind"] in dict(VENTANAS) and isinstance(x["percent"], (int, float)):
                    fin = x.get("resets_at")
                    datos[x["kind"]] = (x["percent"], datetime.fromisoformat(fin).timestamp() if fin else None)
            return datos or None
        except (ValueError, KeyError, TypeError):
            continue
    return None


def falta(segundos, t=str):
    """«2 h 14 min», «3 d 5 h», «8 min»."""
    minutos = max(1, int(segundos // 60))
    dias, horas, minutos = minutos // 1440, minutos % 1440 // 60, minutos % 60
    if dias:
        return t("{} d {} h").format(dias, horas)
    return t("{} h {} min").format(horas, f"{minutos:02}") if horas else t("{} min").format(minutos)


class Detector:
    """Dice si lo que hay delante en una terminal es Claude Code."""

    def __init__(self):
        self._grupo, self._hay, self._otra = None, False, 0

    def mirar(self, maestro, shell):
        """maestro: el de la terminal. shell: el pid de su shell."""
        try:
            grupo = os.tcgetpgrp(maestro)
        except (OSError, TypeError):
            return False
        if grupo == shell:
            self._grupo = None
            return False
        ahora = time.monotonic()
        if grupo != self._grupo or ahora >= self._otra:  # mirar todos los procesos cuesta algo
            self._grupo, self._otra = grupo, ahora + 2
            self._hay = self._es_claude(grupo) or self._en_el_grupo(grupo)
        return self._hay

    @staticmethod
    def _es_claude(pid):
        try:
            return Path(f"/proc/{pid}/comm").read_text().strip() == "claude"
        except OSError:
            return False

    def _en_el_grupo(self, grupo):
        """Lanzado desde un guion, el primero del grupo es el guion."""
        for nombre in os.listdir("/proc"):
            if nombre.isdigit() and self._es_claude(nombre):
                try:
                    if os.getpgid(int(nombre)) == grupo:
                        return True
                except OSError:
                    pass
        return False


class LectorUso:
    """Pregunta en un hilo aparte. Lo leído se recoge desde el de la ventana, con recoger()."""

    def __init__(self, entorno):
        self._entorno, self._hilo, self._ultima, self._leido = entorno, None, float("-inf"), None

    def pedir(self, prisa=False):
        if self._hilo or time.monotonic() - self._ultima < (SEPARACION if prisa else CADA):
            return
        self._ultima = time.monotonic()
        self._leido = None
        self._hilo = threading.Thread(target=self._leer, daemon=True)
        self._hilo.start()

    def _leer(self):
        entorno = self._entorno()
        suyo = Path.home() / ".local/bin/claude"  # recién instalado puede no estar aún en el PATH
        programa = shutil.which("claude", path=entorno.get("PATH")) or str(suyo)
        try:
            p = subprocess.run([programa, *ORDEN], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, cwd=tempfile.gettempdir(), env=entorno, timeout=20)
            self._leido = leer_informe(p.stdout.decode("utf-8", "replace"))
        except (OSError, subprocess.SubprocessError):
            pass

    def recoger(self):
        """(si acaba de terminar, lo de leer_informe)"""
        if self._hilo is None or self._hilo.is_alive():
            return False, None
        self._hilo = None
        return True, self._leido


class BarrasUso(tk.Canvas):
    """Dos filas: rótulo, lo que falta para que se renueve, barra y porcentaje."""
    FILA, GRUESO, HUECO = 16, 8, 8
    MAXIMO, BARRA = 360, 40  # lo más ancho que se pone, y lo menos que mide la barra

    def __init__(self, padre, colores, letra, entorno, t=str):
        """colores: texto, gris, borde, acento, claro, amarillo y rojo. t: traduce un texto."""
        super().__init__(padre, height=2 * self.FILA, width=1, highlightthickness=0, bd=0, bg=colores["fondo"])
        self.c, self.t = colores, t
        self.letra = tkfont.Font(root=self, family=letra, size=-12)
        self.negrita = tkfont.Font(root=self, family=letra, size=-12, weight="bold")
        self.datos, self.cuando, self.activa = {}, None, False
        self.lector, self.detector, self._pintado = LectorUso(entorno), Detector(), None
        self.bind("<Configure>", lambda _e: self.pintar())

    def vigilar(self, sesion):
        """Hay que llamarla a menudo. Devuelve si hay que enseñar las barras."""
        self.activa = bool(sesion and sesion.maestro is not None and sesion.proceso
                           and self.detector.mirar(sesion.maestro, sesion.proceso.pid))
        acabado, datos = self.lector.recoger()
        if acabado and datos:  # si no se ha podido leer se dejan los de antes, que ya dirán de cuándo son
            self.datos, self.cuando = datos, time.time()
        if self.activa:
            self.lector.pedir(prisa=not self.datos or any(
                fin and fin <= time.time() for _p, fin in self.datos.values()))
            self.pintar()
        return self.activa

    def viejo(self):
        return self.cuando is not None and time.time() - self.cuando > VIEJO

    def fila(self, tipo):
        """(tiempo que falta, porcentaje o None)"""
        if tipo not in self.datos:
            return self.t("sin datos"), None
        porcentaje, fin = self.datos[tipo]
        if fin is None:
            return self.t("sin empezar") if porcentaje == 0 else "", porcentaje
        if fin <= time.time():  # ese porcentaje ya no vale, y el nuevo no se inventa
            return self.t("sin datos"), None
        return falta(fin - time.time(), self.t), porcentaje

    def _filas(self):
        filas = []
        for tipo, nombre in VENTANAS:
            tiempo, usado = self.fila(tipo)
            cuanto = "—" if usado is None else f"{usado:.0f} %"
            if usado is not None and self.viejo():
                cuanto += f" ({datetime.fromtimestamp(self.cuando):%H:%M})"
            filas.append((self.t(nombre), tiempo, usado, cuanto))
        return filas

    def _columnas(self, filas):
        return (max(self.negrita.measure(f[0]) for f in filas), max(self.letra.measure(f[1]) for f in filas),
                max(self.negrita.measure(f[3]) for f in [*filas, ("", "", 0, "100 %")]))

    def minimo(self):
        """El ancho que hace falta para que se lea todo, con su barra."""
        return sum(self._columnas(self._filas())) + self.HUECO * 3 + self.BARRA

    def _raya(self, x, y, ancho, color):
        """Una barra de puntas redondas; color(de 0 a 1) da el de cada columna."""
        r = self.GRUESO / 2
        for i in range(ancho):
            borde = min(i, ancho - 1 - i) + 0.5
            alto = r if borde >= r else (r * r - (r - borde) ** 2) ** 0.5
            self.create_line(x + i, round(y - alto), x + i, round(y + alto), fill=color(i / max(1, ancho - 1)))

    def _mezcla(self, uno, otro):
        a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (uno, otro))
        return lambda p: "#" + "".join(f"{round(x + (y - x) * p):02x}" for x, y in zip(a, b))

    def pintar(self):
        ancho, filas, c = self.winfo_width(), self._filas(), self.c
        if ancho < 20 or (ancho, filas) == self._pintado:
            return
        self._pintado = ancho, filas
        self.delete("all")
        nombres, tiempos, cuantos = self._columnas(filas)
        if nombres + tiempos + cuantos + 2 * self.HUECO > ancho:  # ni los números: «Ses 2h14min 86 %»
            filas = [(n[:3], tiempo.replace(" ", ""), usado, cuanto.split(" (")[0])
                     for n, tiempo, usado, cuanto in filas]
            nombres, tiempos, cuantos = self._columnas(filas)
        x = nombres + self.HUECO + tiempos + self.HUECO
        largo = ancho - x - self.HUECO - cuantos
        texto = c["gris"] if self.viejo() else c["texto"]
        for i, (nombre, tiempo, usado, cuanto) in enumerate(filas):
            y = i * self.FILA + self.FILA // 2
            self.create_text(0, y, text=nombre, anchor="w", font=self.negrita, fill=texto)
            self.create_text(x - self.HUECO, y, text=tiempo, anchor="e", font=self.letra, fill=c["gris"])
            self.create_text(ancho, y, text=cuanto, anchor="e", font=self.negrita,
                             fill=c["gris"] if usado is None else texto)
            if largo < self.BARRA:  # no cabe: quedan los números
                continue
            self._raya(x, y, largo, lambda _p: c["borde"])
            if usado:
                a, b = ((c["rojo"], c["rojo"]) if usado >= 95 else (c["acento"], c["amarillo"]) if usado >= 80
                        else (c["acento"], c["claro"]))
                self._raya(x, y, max(self.GRUESO, round(largo * min(usado, 100) / 100)), self._mezcla(a, b))
