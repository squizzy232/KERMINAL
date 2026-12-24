"""La web oficial de ChatGPT, Claude o Gemini, con tu cuenta, dentro del panel IA de KERMINAL.

Lo arranca kerminal.py en otro proceso y se cuelga del marco cuyo id de X le pasan. La página solo
puede estar en su web o en las de iniciar sesión: los demás enlaces se abren en tu navegador.
La sesión de cada una se guarda en perfil-ia/<ia>/.

Lee avisos por la entrada estándar, una línea JSON cada uno: {"tamano": [ancho, alto]} y
{"salir": true} (que se ponga a la vista). Si se cierra, se cierra él. Escribe por AVISAR una "l"
cuando la web ya se puede ver y una "t" cuando se lleva el teclado.

Uso: python ia.py <ia> <carpeta del perfil> <id del marco> <ancho> <alto>
"""
import ctypes
import json
import os
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

# Donde puede estar la página de cada una, con sus subdominios. "sitio/ruta/": solo lo que empieza así
SITIOS = {
    "chatgpt": ("https://chatgpt.com/", ("chatgpt.com", "openai.com", "accounts.google.com",
                                         "appleid.apple.com", "login.microsoftonline.com",
                                         "login.live.com")),
    "claude": ("https://claude.ai/", ("claude.ai", "accounts.google.com", "appleid.apple.com")),
    "gemini": ("https://gemini.google.com/", ("gemini.google.com", "accounts.google.com",
                                              "consent.google.com", "accounts.youtube.com",
                                              "www.google.com/accounts/")),
}
FALTAN_LIBRERIAS = 3  # código de salida (lo mira kerminal.py)
FONDO = "#15111f"
SUBIDA = 320          # milisegundos que tarda la web en subir a su sitio
MENU = """QMenu { background: #15111f; color: #f1edff; border: 1px solid #2d2440; padding: 4px; }
QMenu::item { padding: 6px 22px; } QMenu::item:selected { background: #8b3dff; }"""


def permitido(url, ia):
    partes = urlsplit(url or "")
    if partes.scheme != "https":
        return partes.scheme in ("about", "data", "blob")
    host = (partes.hostname or "").lower()
    for sitio in SITIOS[ia][1]:
        dominio, barra, ruta = sitio.partition("/")
        if barra:
            if host == dominio and partes.path.startswith("/" + ruta):
                return True
        elif host == dominio or host.endswith("." + dominio):
            return True
    return False


def avisar(letra):
    try:
        os.write(int(os.environ["AVISAR"]), letra)
    except (KeyError, ValueError, OSError):
        pass


def portero(ia):
    """Para las páginas de fuera de esa web y las abre en tu navegador."""
    from qtpy.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

    principal = QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame

    class Portero(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):
            url = info.requestUrl().toString()
            if info.resourceType() == principal and not permitido(url, ia):
                info.block(True)
                if url.startswith(("http://", "https://")):
                    webbrowser.open(url)

    return Portero()


def dar_teclado():
    """Función que da el teclado de X a una ventana: metida en otra, Qt no lo pide al hacer clic."""
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    x11.XFlush.argtypes = [ctypes.c_void_p]
    pantalla = x11.XOpenDisplay(None)

    def dar(ventana):
        if pantalla:
            x11.XSetInputFocus(pantalla, ventana, 2, 0)
            x11.XFlush(pantalla)
            avisar(b"t")
    return dar


def menu_copiar(vista):
    """Clic derecho: Copiar si hay algo marcado, y Pegar en los campos de escribir."""
    from qtpy.QtCore import Qt
    from qtpy.QtGui import QCursor
    from qtpy.QtWidgets import QMenu

    def abrir(_punto):
        pagina, pulsado = vista.page(), vista.lastContextMenuRequest()
        opciones = [("Copiar", pagina.WebAction.Copy)] if pagina.hasSelection() else []
        if pulsado is not None and pulsado.isContentEditable():
            opciones.append(("Pegar", pagina.WebAction.Paste))
        if not opciones:
            return
        menu = vista.menu_copiar = QMenu(vista)
        menu.setStyleSheet(MENU)
        for texto, accion in opciones:
            menu.addAction(texto).triggered.connect(lambda *_, a=accion: pagina.triggerAction(a))
        menu.popup(QCursor.pos())

    vista.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    vista.customContextMenuRequested.connect(abrir)


class Navegador:
    def __init__(self, ia, perfil, hueco, ancho, alto):
        import webview
        self.webview, self.ia, self.perfil = webview, ia, perfil
        self.hueco, self.tamano, self.escala = hueco, (ancho, alto), 1.0
        self.puente = None
        self.ventana = webview.create_window(ia, SITIOS[ia][0], width=ancho, height=alto,
                                             background_color=FONDO, frameless=True,
                                             text_select=True, easy_drag=False)
        self.ventana.events.before_show += self._preparar

    def arrancar(self):
        threading.Thread(target=self._escuchar, daemon=True).start()
        self.webview.start(gui="qt", private_mode=False, storage_path=self.perfil)

    def _logicos(self, tamano):
        return tuple(max(1, round(n / self.escala)) for n in tamano)

    def _preparar(self, window):
        from qtpy.QtCore import (QEasingCurve, QEvent, QLocale, QObject, QPoint, QPropertyAnimation, QTimer,
                                 QUrl, Signal)
        from qtpy.QtGui import QWindow
        from qtpy.QtWidgets import QApplication

        vista = window.native
        web, pagina = vista.webview, vista.webview.page()
        menu_copiar(web)
        vista.portero = portero(self.ia)  # guardado: que no se borre
        vista.profile.setUrlRequestInterceptor(vista.portero)
        idioma = QLocale.system().name().replace("_", "-")  # el del sistema
        if len(idioma) > 1:
            vista.profile.setHttpAcceptLanguage(f"{idioma},{idioma[:2]};q=0.9,en;q=0.5")
        buena = [SITIOS[self.ia][0]]

        def apuntar(url):
            if permitido(url.toString(), self.ia):
                buena[0] = url.toString()

        def volver(_bien):  # lo bloqueado deja una página de error: a la última buena
            if not permitido(pagina.url().toString(), self.ia):
                QTimer.singleShot(0, lambda: web.setUrl(QUrl(buena[0])))
        pagina.urlChanged.connect(apuntar)
        pagina.loadFinished.connect(volver)

        # Colgarse del marco de KERMINAL, fuera de la vista hasta que haya algo que ver
        vista.winId()
        vista.windowHandle().setParent(QWindow.fromWinId(self.hueco))
        self.escala = vista.devicePixelRatioF()
        vista.setGeometry(0, 0, *self._logicos(self.tamano))
        vista.move(20000, 0)
        estado = {"fuera": True, "avisada": False}

        def salir(*_):
            if estado["fuera"]:
                estado["fuera"] = False
                sube = vista.sube = QPropertyAnimation(vista, b"pos", vista)
                sube.setDuration(SUBIDA)
                sube.setStartValue(QPoint(0, vista.height()))
                sube.setEndValue(QPoint(0, 0))
                sube.setEasingCurve(QEasingCurve.Type.OutCubic)
                sube.start()

        def lista(*_):
            if not estado["avisada"]:
                estado["avisada"] = True
                avisar(b"l")
                QTimer.singleShot(1500, salir)  # por si no contestan
        pagina.loadProgress.connect(lambda parte: parte >= 80 and lista())
        pagina.loadFinished.connect(lista)
        QTimer.singleShot(15000, lista)

        class Puente(QObject):
            salir = Signal()

        self.puente = vista.puente = Puente()
        self.puente.salir.connect(salir)

        teclado = dar_teclado()

        class Clic(QObject):
            def eventFilter(self, objeto, evento):
                if evento.type() == QEvent.Type.MouseButtonPress and objeto is vista.windowHandle():
                    teclado(int(vista.winId()))
                return False
        vista.clic = Clic(vista)
        QApplication.instance().installEventFilter(vista.clic)

    def _escuchar(self):
        for linea in sys.stdin:
            try:
                aviso = json.loads(linea)
                if "tamano" in aviso:
                    self.ventana.resize(*self._logicos(aviso["tamano"]))
                elif "salir" in aviso and self.puente is not None:
                    self.puente.salir.emit()
            except Exception as error:
                print(f"No se pudo aplicar {linea.strip()}: {error!r}", file=sys.stderr, flush=True)
        # KERMINAL se ha cerrado: con calma (así se guarda la sesión) y, si no, a la fuerza
        reloj = threading.Timer(5, os._exit, (0,))
        reloj.daemon = True
        reloj.start()
        self.ventana.destroy()


def main(argv):
    ia, perfil, hueco, ancho, alto = argv[1:]
    os.environ["QT_QPA_PLATFORM"] = "xcb"  # colgarse de otra ventana solo se puede en X11
    try:
        import webview  # noqa: F401
        from qtpy import QtWebEngineWidgets  # noqa: F401
    except ImportError as error:
        print(f"Falta {error.name or error}", file=sys.stderr)
        return FALTAN_LIBRERIAS
    Navegador(ia, str(Path(perfil) / ia), int(hueco), int(ancho), int(alto)).arrancar()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
