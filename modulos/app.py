"""La ventana principal."""
import shutil
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox

import uso

from . import comun
from .acceso import _ruta_acceso, instalar_acceso
from .comun import (
    ACENTO, ACENTO_HOVER, BASE, BORDE, COLORES_USO, FONDO, FUENTE, GRIS, ROJO, SUPERFICIE, SUPERFICIE2,
    TEXTO, VERDE
)
from .datos import Base, cargar_ajustes, guardar_ajustes
from .fondo import Fuego, FuegoAbajo, Red
from .panel_ia import PanelIA
from .sesion import _entorno_terminal
from .terminal import Terminal
from .widgets import Boton, Titulo, animar, aparecer, etiqueta, menu, mezclar, recortar, repintar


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
        self.f_mono = tkfont.Font(family=comun.MONO, size=9)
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
                        insertbackground=TEXTO, relief="flat", font=(comun.MONO, 10), wrap="word",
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
