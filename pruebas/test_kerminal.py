"""Pruebas de lo que no se ve: la base de datos, el filtro, la pantalla y la sesión de terminal.

No abren ventanas ni tocan tus datos: usan carpetas temporales. Uso, en la carpeta de KERMINAL:
.venv/bin/python -m unittest discover pruebas
"""
import json
import os
import pty
import select
import shutil
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modulos import sesion as k  # noqa: E402
from modulos.datos import Base  # noqa: E402
import uso  # noqa: E402


def setUpModule():
    # Lanzadas en segundo plano, Ctrl+C llega ignorado y lo heredarían las shells
    signal.signal(signal.SIGINT, signal.default_int_handler)


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp(prefix="kerminal-prueba-"))
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)


class PruebaBase(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.base = Base(self.carpeta / "datos" / "comandos.db")
        self.addCleanup(self.base.cerrar)

    def nombres(self):
        return [c["nombre"] for c in self.base.lista()]

    def test_guarda_cambia_ordena_y_borra(self):
        a, b, c = (self.base.nuevo(n, f"echo {n}") for n in ("a", "b", "c"))
        self.assertEqual(self.nombres(), ["a", "b", "c"])
        self.base.ordenar([c, a, b])
        self.base.cambiar({**a, "nombre": "ñ", "comando": "uno\ndos"})
        self.base.borrar(b)
        self.assertEqual(self.nombres(), ["c", "ñ"])
        self.assertEqual(self.base.lista()[1]["comando"], "uno\ndos")

    def test_solo_la_lee_su_usuario(self):
        archivo = self.carpeta / "datos" / "comandos.db"
        self.assertEqual(archivo.stat().st_mode & 0o777, 0o600)

    def test_sigue_ahi_al_volver_a_abrirla(self):
        self.base.nuevo("a", "echo a")
        otra = Base(self.carpeta / "datos" / "comandos.db")
        self.addCleanup(otra.cerrar)
        self.assertEqual([c["nombre"] for c in otra.lista()], ["a"])


class PruebaFiltro(unittest.TestCase):
    def setUp(self):
        self.contestado, self.avisos = [], []
        self.filtro = k.Filtro(self.contestado.append, self.avisos.append)

    def test_deja_el_texto_y_quita_lo_que_pyte_no_entiende(self):
        self.assertEqual(self.filtro("hola\x1b[31mñ\x1b[0m"), "hola\x1b[31mñ\x1b[0m")
        self.assertEqual(self.filtro("a\x1b[>4;2mb\x1b[?u\x1bPq1\x1b\\c"), "abc")

    def test_colores_con_dos_puntos(self):
        self.assertEqual(self.filtro("\x1b[38:2::1:2:3m"), "\x1b[38;2;1;2;3m")

    def test_secuencias_partidas_por_cualquier_sitio(self):
        texto = "a\x1b[38:2::1:2:3mb\x1b]7717;x;3\x07c\x1b]11;?\x1b\\d"
        for corte in range(len(texto) + 1):
            self.setUp()
            self.assertEqual(self.filtro(texto[:corte]) + self.filtro(texto[corte:]), "a\x1b[38;2;1;2;3mbcd")
            self.assertEqual(self.avisos, ["x;3"])
            self.assertEqual(len(self.contestado), 1)


class PruebaPantalla(unittest.TestCase):
    def setUp(self):
        self.pantalla = k.Pantalla(10, 3, lambda _t: None)
        self.flujo = k.pyte.Stream(self.pantalla)

    def texto(self):
        return [linea.rstrip() for linea in self.pantalla.display]

    def test_lo_que_sube_va_al_historial(self):
        self.flujo.feed("1\r\n2\r\n3\r\n4")
        self.assertEqual(self.texto(), ["2", "3", "4"])
        self.assertEqual([linea[0].data for linea in self.pantalla.subidas], ["1"])

    def test_pantalla_alternativa(self):
        self.flujo.feed("hola\x1b[?1049h\x1b[Hotra\r\n\r\n\r\n\r\n")
        self.assertEqual(self.pantalla.subidas, [])
        self.flujo.feed("\x1b[?1049l")
        self.assertEqual(self.texto()[0], "hola")

    def test_encoger_no_pierde_lineas(self):
        self.flujo.feed("1\r\n2\r\n3")
        self.pantalla.resize(2, 10)
        self.assertEqual(self.texto(), ["2", "3"])
        self.assertEqual(len(self.pantalla.subidas), 1)


class PruebaDibujo(unittest.TestCase):
    """El camino rápido de draw deja la pantalla igual que pyte."""

    TEXTOS = ("hola", "x" * 25, "\x1b[1;31mrojo\x1b[0m normal", "ñandú 日本 fin", "\x1b[4hdentro\x1b[4l",
              "\x1b(0lqqk\x1b(B", "\x1b[1;8Habc", "\x1b[?7l" + "y" * 15 + "\x1b[?7h", "e\u0301 a")

    def test_igual_que_pyte(self):
        nuestra, suya = k.Pantalla(10, 4, lambda _: None), k.pyte.Screen(10, 4)
        for texto in self.TEXTOS:
            for pantalla in (nuestra, suya):
                k.pyte.Stream(pantalla).feed(texto)
            with self.subTest(texto):
                self.assertEqual([[nuestra.buffer[y][x] for x in range(10)] for y in range(4)],
                                 [[suya.buffer[y][x] for x in range(10)] for y in range(4)])
                self.assertEqual((nuestra.cursor.x, nuestra.cursor.y), (suya.cursor.x, suya.cursor.y))
                self.assertEqual(nuestra.dirty, suya.dirty)

    def test_borrar_lineas_sin_nada_debajo(self):
        pantalla = k.Pantalla(10, 4, lambda _: None)
        k.pyte.Stream(pantalla).feed("hola\x1b[M")
        self.assertEqual(pantalla.display[0].strip(), "")


class PruebaRueda(unittest.TestCase):
    def setUp(self):
        self.pantalla = k.Pantalla(10, 3, lambda _t: None)
        self.flujo = k.pyte.Stream(self.pantalla)

    def test_normal_mueve_el_historial(self):
        self.assertIsNone(self.pantalla.rueda(False, 0, 0))

    def test_pantalla_completa_manda_flechas(self):
        self.flujo.feed("\x1b[?1049h")
        self.assertEqual(self.pantalla.rueda(False, 0, 0), "\x1b[A" * 3)
        self.flujo.feed("\x1b[?1h")
        self.assertEqual(self.pantalla.rueda(True, 0, 0), "\x1bOB" * 3)
        self.flujo.feed("\x1b[?1049l")
        self.assertIsNone(self.pantalla.rueda(True, 0, 0))

    def test_programa_con_raton(self):
        self.flujo.feed("\x1b[?1000h")
        self.assertEqual(self.pantalla.rueda(False, 1, 1), "\x1b[M`\"\"")
        self.flujo.feed("\x1b[?1006h")
        self.assertEqual(self.pantalla.rueda(True, 99, 1), "\x1b[<65;10;2M")
        self.flujo.feed("\x1b[?1000l")
        self.assertIsNone(self.pantalla.rueda(True, 0, 0))


class ConSesion(ConCarpeta):
    shell = "bash"

    def abrir(self, shell=None, **archivos):
        """Una sesión con esa shell y una carpeta personal vacía (o con esos archivos)."""
        ruta = shutil.which(shell or self.shell)
        if not ruta:
            self.skipTest(f"no está {shell or self.shell}")
        for nombre, texto in archivos.items():
            (self.carpeta / f".{nombre}").write_text(texto)
        for quita in ("ZDOTDIR", "HISTFILE", "PROMPT_COMMAND"):
            os.environ.pop(quita, None)
        cambios = {"HOME": str(self.carpeta), "XDG_CONFIG_HOME": str(self.carpeta / "config"),
                   "XDG_DATA_HOME": str(self.carpeta / "datos")}
        for parche in (mock.patch.dict(os.environ, cambios), mock.patch.object(k, "SHELL", ruta)):
            parche.start()
            self.addCleanup(parche.stop)
        if shell == "zsh" and "zshrc" not in archivos:
            (self.carpeta / ".zshrc").write_text("PROMPT='$ '\n")  # si no, sale su asistente
        self.sesion = s = k.Sesion(24, 100)
        s.arrancar()
        self.addCleanup(s.cerrar)
        self.salida = []
        filtro = s.filtro
        s.filtro = lambda texto: self.salida.append(texto) or filtro(texto)
        self.assertTrue(self.hasta(lambda: s.avisa, 10), "la shell no ha avisado de que está lista")
        self.leer(0.3)
        return s

    def leer(self, segundos):
        self.hasta(lambda: False, segundos)

    def hasta(self, listo, segundos):
        """Hace lo que haría la ventana: leer y enviar cuando se puede."""
        s, fin = self.sesion, time.monotonic() + segundos
        while not listo():
            if time.monotonic() > fin:
                return False
            lee, escribe, _ = select.select([s.maestro], [s.maestro] if s.cola else [], [], 0.02)
            if escribe:
                s.vaciar()
            if lee:
                s.leer()
        return True

    def lanzar(self, comando):
        self.sesion.ejecutar(comando)
        self.assertTrue(self.hasta(self.ocupada, 5), "no ha arrancado")
        self.leer(0.4)

    def ocupada(self):
        self.sesion.vigilar()
        return self.sesion.ocupada

    def libre(self):
        return not self.ocupada()


def texto_de(bytes_):
    linea = "áéíóú ñ € 漢字 😀 0123456789 abcdefghij\n"
    return (linea * (bytes_ // len(linea.encode()) + 1))


class PruebaPegar(ConSesion):
    TAMANOS = (20_000, 100_000, 1_000_000)

    def comprobar_pegado(self, comando, tamano, fin="\x04"):
        s = self.abrir()
        self.lanzar(comando)
        texto = texto_de(tamano)
        antes = time.monotonic()
        s.pegar(texto.replace("\n", "\r"))
        self.assertLess(time.monotonic() - antes, 0.5, "pegar no puede esperar")
        s.escribir(fin)
        self.assertTrue(self.hasta(self.libre, 40), "no ha acabado")
        self.assertEqual((self.carpeta / "sale").read_text(), texto)

    def test_cat(self):
        for tamano in self.TAMANOS:
            with self.subTest(tamano):
                self.comprobar_pegado("cat > sale", tamano)

    def test_python(self):
        (self.carpeta / "lee.py").write_text("import sys\nopen('sale', 'w').write(sys.stdin.read())\n")
        for tamano in self.TAMANOS:
            with self.subTest(tamano):
                self.comprobar_pegado(f"{sys.executable} lee.py", tamano)

    def test_pegado_entre_corchetes_entero(self):
        """Un programa que lee tecla a tecla recibe el pegado con su principio y su final."""
        (self.carpeta / "crudo.py").write_text(
            "import os, sys, tty\ntty.setraw(0)\nos.write(1, b'\\x1b[?2004h')\nd = b''\n"
            "while not d.endswith(b'\\x1b[201~'): d += os.read(0, 4096)\n"
            "open('sale', 'wb').write(d)\nos.write(1, b'\\x1b[?2004l')\n")
        s = self.abrir()
        self.lanzar(f"{sys.executable} crudo.py")
        texto = texto_de(1_000_000)
        s.pegar(texto + "\x1b[201~trampa")
        self.assertTrue(self.hasta(self.libre, 30))
        self.assertEqual((self.carpeta / "sale").read_bytes().decode(), f"\x1b[200~{texto}trampa\x1b[201~")

    def test_ctrl_c_con_cola(self):
        """Aunque el programa no lea nada, Ctrl+C llega, y lo que faltaba no acaba en la shell."""
        s = self.abrir()
        for tamano in (5_000, 1_000_000):
            with self.subTest(tamano):
                self.lanzar("sleep 60")
                s.pegar("touch mal\r" * (tamano // 10))
                s.parar()
                self.assertTrue(self.hasta(self.libre, 3), "no ha parado")
                self.leer(0.5)
                self.assertFalse(s.cola)
                self.assertFalse((self.carpeta / "mal").exists())

    def test_ctrl_c_no_corta_una_letra(self):
        (self.carpeta / "crudo.py").write_text(
            "import os, time, tty\ntty.setraw(0)\nos.write(1, b'\\x1b[?2004h')\ntime.sleep(1.5)\nd = b''\n"
            "while not d.endswith(b'\\x03'): d += os.read(0, 4096)\nopen('sale', 'wb').write(d)\n")
        s = self.abrir()
        self.lanzar(f"{sys.executable} crudo.py")
        s.pegar("€" * 300_000)
        self.assertTrue(s.cola)
        s.parar()
        self.assertTrue(self.hasta(self.libre, 10))
        texto = (self.carpeta / "sale").read_bytes().decode()
        self.assertRegex(texto, r"\A\x1b\[200~€+\x1b\[201~\x03\Z")

    def test_cerrar_con_cola(self):
        s = self.abrir()
        self.lanzar("sleep 60")
        s.pegar("a\r" * 500_000)
        antes = time.monotonic()
        s.cerrar()
        self.assertLess(time.monotonic() - antes, 1.5)


BIEN, DUDA, PARADO = ("bien", 0), ("duda", None), ("parado", 130)


def mal(codigo=None):
    return "mal", codigo


TRES = ("bash", "zsh", "fish")
# comando -> cómo tiene que acabar, en las tres o en cada una (Bash, Zsh y Fish)
CASOS = {
    "true": BIEN,
    "false": mal(1),
    "sh -c 'exit 7'": mal(7),
    "no_existe_esto": mal(127),
    # Varias líneas: cuenta el primer fallo, y se ejecutan todas
    "ls /no_existe\necho listo": mal(2),
    "sh -c 'exit 4'\nsh -c 'exit 5'\ntrue": mal(4),
    "true\necho 'a; b (c) | d & e'\ntrue": BIEN,
    "true\n\n# un comentario; con (cosas)\ntrue": (BIEN, mal(127), BIEN),  # Zsh, al teclear, no los admite
    "sleep 0.4\nsh -c 'exit 3'\nsleep 0.4": mal(3),
    "echo uno \\\n  dos\ntrue": BIEN,
    "false; true": (mal(1), mal(1), DUDA),
    "true; true": (BIEN, BIEN, DUDA),
    # Fallos controlados
    "false || true": BIEN,
    "false || true\ntrue": BIEN,
    "! false": BIEN,
    # Lo que puede esconder un fallo
    "false | true": DUDA,
    "true | true": BIEN,
    "true | false": mal(1),
    "false | true\ntrue": DUDA,
    "true && false\ntrue": mal(1),
    "false && true\ntrue": (DUDA, DUDA, mal(1)),
    "! true\ntrue": (DUDA, DUDA, mal(1)),
    "echo $(false)": DUDA,
    "false &": (DUDA, DUDA, mal(1)),  # en Fish es suya y no llega a ir por detrás
    'eval "false; true"': DUDA,
}
CASOS_SH = {  # Bash y Zsh
    "if false; then echo a; fi": BIEN,
    "if false\nthen\n  echo a\nfi\necho b": BIEN,
    "if true\nthen\n  false\n  true\nfi\ntrue": mal(1),
    "for i in 1 2; do\n  echo $i\ndone\ntrue": BIEN,
    "for i in 3 4; do\n  sh -c \"exit $i\"\n  true\ndone": mal(3),
    "while false; do true; done\ntrue": BIEN,
    "f() {\n  false\n  true\n}\nf": DUDA,
    "(false; true)": DUDA,
    "cat <<FIN\nit's; (raro) | &\nFIN\ntrue": BIEN,
    "cat <<FIN\n$(false)\nFIN": DUDA,
    "cat <<'FIN'\n$(false)\nFIN": BIEN,
    "trap 'true' ERR\nfalse\ntrap - ERR\ntrue": DUDA,
}
CASOS_FISH = {
    "false": mal(1),
    "set x hola": DUDA,  # deja el código de lo anterior
    "set x hola\ntrue": DUDA,
    "false\nset x hola": mal(1),
    "true\nset x hola": BIEN,
    "if false\n  echo a\nend\necho b": DUDA,
    "false\nor true": BIEN,
    "true\nand false\ntrue": mal(1),
    "for i in 1 2\n  false\n  true\nend": DUDA,
    "function f\n  set -l x 1\n  echo $x\nend\nf": DUDA,
    "set -l x hola\ntest \"$x\" = hola\nor touch roto": DUDA,
    "set x hola\ntest \"$x\" = hola\ntrue": BIEN,
    "sh -c 'exit 6'\ntest $status = 6": mal(6),
}


class PruebaResultado(ConSesion):
    INICIO = {"bash": {"bashrc": "PS1='$ '\n"}, "zsh": {"zshrc": "PROMPT='$ '\n"}, "fish": {}}

    def resultado(self, comando, segundos=8):
        s, sale = self.sesion, []
        s.ejecutar_y_mirar(comando)

        def listo():
            s.vigilar()
            resultado = s.recoger()
            if resultado:
                sale.append(resultado)
            return bool(sale)
        self.hasta(listo, segundos)
        return sale[0] if sale else None

    def comprobar(self, shell, casos, **archivos):
        self.abrir(shell, **(archivos or self.INICIO[shell]))
        for comando, espera in casos.items():
            if isinstance(espera[0], tuple):
                espera = espera[TRES.index(shell)]
            with self.subTest(shell=shell, comando=comando):
                self.assertEqual(self.resultado(comando), espera)
        self.assertFalse((self.carpeta / "roto").exists())
        self.sin_rastro()

    def sin_rastro(self):
        """Ni en la pantalla ni en lo que ha subido."""
        self.leer(0.3)
        p = self.sesion.pantalla
        lineas = [*(p.buffer[y] for y in range(p.lines))]
        texto = "\n".join("".join(fila[x].data for x in range(p.columns)) for fila in lineas)
        for rastro in ("7717", "kerminal"):
            self.assertNotIn(rastro, texto)

    def test_casos_bash(self):
        self.comprobar("bash", {**CASOS, **CASOS_SH})

    def test_casos_zsh(self):
        self.comprobar("zsh", {**CASOS, **CASOS_SH})

    def test_casos_fish(self):
        self.comprobar("fish", {**CASOS_FISH, **CASOS})

    def test_ctrl_c(self):
        for shell in TRES:
            for comando in ("sleep 30", "true\nsleep 30\ntouch mal", "false\nsleep 30\ntouch mal"):
                with self.subTest(shell=shell, comando=comando):
                    (self.carpeta / "mal").unlink(missing_ok=True)
                    s = self.abrir(shell, **self.INICIO[shell])
                    s.ejecutar_y_mirar(comando)
                    self.assertTrue(self.hasta(lambda: self.ocupada() and k._nombre(
                        os.tcgetpgrp(s.maestro)) == "sleep", 5))
                    s.parar()
                    sale = []
                    self.hasta(lambda: self.libre() and sale.append(s.recoger()) or any(sale), 5)
                    self.assertEqual(sale[-1], PARADO)
                    self.leer(0.3)
                    if shell != "bash":  # Bash sigue con las demás líneas
                        self.assertFalse((self.carpeta / "mal").exists())

    def test_se_conserva_lo_que_hace_en_la_shell(self):
        for shell in TRES:
            with self.subTest(shell):
                (self.carpeta / "sub").mkdir(exist_ok=True)
                self.abrir(shell, **self.INICIO[shell])
                pon = "set -gx MIA si" if shell == "fish" else "export MIA=si"
                self.assertEqual(self.resultado(f"cd sub\n{pon}\nalias mio='echo alias'\ntrue"), BIEN)
                self.sesion.ejecutar("echo (pwd) $MIA (mio) > ~/sale" if shell == "fish"
                                     else "echo $(pwd) $MIA $(mio) > ~/sale")
                self.leer(0.8)
                self.assertEqual((self.carpeta / "sale").read_text(), f"{self.carpeta}/sub si alias\n")

    def test_historial(self):
        """Una sola entrada, la del comando entero, y nada de KERMINAL."""
        comando = "echo uno\nfalse\necho 'dos  tres'"
        for shell in TRES:
            with self.subTest(shell):
                self.abrir(shell, **{"bash": {"bashrc": "HISTFILE=~/h\nshopt -s cmdhist lithist\n"},
                                     "zsh": {"zshrc": "PROMPT='$ '\nHISTSIZE=99\n"}, "fish": {}}[shell])
                self.assertEqual(self.resultado(comando), mal(1))
                self.leer(0.3)
                self.sesion.ejecutar({"bash": "HISTTIMEFORMAT= history > ~/sale", "zsh": "fc -ln 1 > ~/sale",
                                      "fish": "history --null | string split0 | string collect > ~/sale"}[shell])
                self.leer(0.8)
                texto = (self.carpeta / "sale").read_text().replace("\\n", "\n")
                self.assertEqual(texto.count("echo uno"), 1, texto)
                if shell == "bash":  # las guarda de una en una
                    self.assertEqual([x.split(None, 1)[1] for x in texto.splitlines()][:3], comando.split("\n"))
                else:
                    self.assertIn(comando, texto)
                self.assertNotIn("kerminal", texto)

    def test_trampa_del_usuario(self):
        """Si ya tiene la suya, sigue igual y salta como siempre; y aquí no se da nada por bueno."""
        trampa = "trap 'echo SALTA >> ~/saltos' {}\n"
        for shell, archivo, nombre, ver in (("bash", "bashrc", "ERR", "trap -p ERR"),
                                            ("zsh", "zshrc", "ZERR", "trap")):
            with self.subTest(shell):
                (self.carpeta / "saltos").unlink(missing_ok=True)
                self.abrir(shell, **{archivo: "PS1='$ '\n" + trampa.format(nombre)})
                (self.carpeta / "saltos").unlink(missing_ok=True)
                self.assertEqual(self.resultado("true\ntrue"), DUDA)
                self.assertEqual(self.resultado("true"), BIEN)
                self.assertFalse((self.carpeta / "saltos").exists())
                self.assertEqual(self.resultado("false\ntrue"), DUDA)
                self.assertEqual((self.carpeta / "saltos").read_text(), "SALTA\n")
                self.sesion.ejecutar(f"{ver} > ~/sale")
                self.leer(0.5)
                self.assertIn("SALTA", (self.carpeta / "sale").read_text())

    def test_no_queda_trampa(self):
        for shell, ver in (("bash", "trap -p"), ("zsh", "trap")):
            with self.subTest(shell):
                self.abrir(shell, **self.INICIO[shell])
                self.assertEqual(self.resultado("false\ntrue"), mal(1))
                self.sesion.ejecutar(f"{ver} > ~/sale")
                self.leer(0.5)
                self.assertNotIn("kerminal", (self.carpeta / "sale").read_text())

    def test_funciones_y_archivos_del_usuario(self):
        """Lo que falle dentro de una función suya o de un archivo cargado es cosa de ellos."""
        for shell in ("bash", "zsh"):
            with self.subTest(shell):
                (self.carpeta / "suyo").write_text("false\ntrue\n")
                archivo = shell + "rc"
                self.abrir(shell, **{archivo: "PS1='$ '\nsuya() { false; true; }\n"})
                self.assertEqual(self.resultado("suya\n. ~/suyo\ntrue"), BIEN)

    def test_error_de_sintaxis(self):
        for shell in TRES:
            for comando in ("true\necho )\ntrue", "true\nfi fi )"):
                with self.subTest(shell=shell, comando=comando):
                    self.abrir(shell, **self.INICIO[shell])
                    self.assertNotEqual((self.resultado(comando, 1.5) or DUDA)[0], "bien")

    def test_si_se_cierra_la_shell_no_hay_resultado(self):
        for shell in TRES:
            for comando in ("true\nexit 0", "set -e\nfalse\ntrue"):
                if shell == "fish" and "-e" in comando:
                    continue
                with self.subTest(shell=shell, comando=comando):
                    s = self.abrir(shell, **self.INICIO[shell])
                    s.ejecutar_y_mirar(comando)
                    fin = time.monotonic() + 4
                    while s.proceso.poll() is None and time.monotonic() < fin:
                        s.leer()
                        time.sleep(0.02)
                    self.assertIsNotNone(s.proceso.poll())
                    self.assertIsNone(s.recoger())

    def test_configuraciones_con_sus_avisos(self):
        for shell, archivos in (("bash", {"bashrc": "PROMPT_COMMAND='true; X=$?'\n"}),
                                ("bash", {"bashrc": "PROMPT_COMMAND=(true 'X=1')\n"}),
                                ("zsh", {"zshrc": "PROMPT='$ '\nbindkey -v\nprecmd() { true; }\n"})):
            with self.subTest(archivos=archivos):
                self.abrir(shell, **archivos)
                self.assertEqual(self.resultado("true\ntrue"), BIEN)
                self.assertEqual(self.resultado("false\ntrue"), mal(1))
                self.sesion.ejecutar("sh -c 'exit 9'")
                self.leer(0.4)
                self.sesion.ejecutar("echo $? > ~/sale")
                self.leer(0.4)
                self.assertEqual((self.carpeta / "sale").read_text(), "9\n")

    def test_lee_la_configuracion_y_no_la_toca(self):
        for shell, archivos in (("bash", {"bashrc": "MIO=si\n"}),
                                ("zsh", {"zshenv": "MIO=si\n", "zshrc": "PROMPT='$ '\n"})):
            with self.subTest(shell):
                s = self.abrir(shell, **archivos)
                s.ejecutar("echo \"$MIO-${ZDOTDIR:-nada}\" > sale")
                self.leer(0.8)
                self.assertEqual((self.carpeta / "sale").read_text(), "si-nada\n")
                for nombre, texto in archivos.items():
                    self.assertEqual((self.carpeta / f".{nombre}").read_text(), texto)

    def test_no_se_puede_imitar(self):
        self.abrir()
        self.assertEqual(self.resultado("printf '\\e]7717;0;0;;1;\\a'; false"), mal(1))

    def test_dentro_de_otra_shell_no_se_sabe(self):
        self.abrir()
        self.assertIsNone(self.resultado("bash --norc", 1.5))


class PruebaUso(unittest.TestCase):
    def test_informe(self):
        limites = [{"kind": "session", "percent": 98, "resets_at": "2026-12-30T11:40:00+00:00"},
                   {"kind": "weekly_all", "percent": 0, "resets_at": None}, {"kind": "otro", "percent": 5}]
        linea = json.dumps({"usage_report": {"rate_limits": {"limits": limites}}})
        self.assertEqual(uso.leer_informe('{"type": "system"}\nruido\n' + linea),
                         {"session": (98, 1798630800.0), "weekly_all": (0, None)})
        for malo in ("", "ruido", '{"usage_report": null}', "[]"):
            self.assertIsNone(uso.leer_informe(malo))

    def test_falta(self):
        self.assertEqual([uso.falta(s) for s in (5, 480, 8040, 277200)], ["1 min", "8 min", "2 h 14 min", "3 d 5 h"])

    def test_detecta_claude(self):
        """El propio programa, o lanzado desde un guion; y otra cosa, no."""
        carpeta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, carpeta)
        for nombre, texto in (("claude", "sleep 30; :"), ("otro", "sleep 30; :"), ("guion", f"{carpeta}/claude; :")):
            (carpeta / nombre).write_text(f"#!/bin/sh\n{texto}\n")
            (carpeta / nombre).chmod(0o755)
        for nombre, hay in (("claude", True), ("guion", True), ("otro", False)):
            pid, maestro = pty.fork()
            if pid == 0:
                os.execv(carpeta / nombre, [nombre])
            try:
                time.sleep(0.5)
                self.assertEqual(uso.Detector().mirar(maestro, -1), hay, nombre)
                self.assertFalse(uso.Detector().mirar(maestro, pid))  # delante está la shell
            finally:
                os.killpg(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
                os.close(maestro)


class PruebaChats(unittest.TestCase):
    """El botón que abre las conversaciones anteriores de Claude Code, con un Claude de mentira."""

    def setUp(self):
        self.s = k.Sesion(12, 40)
        self.caja, self.apartado, self.enviado = "", "", []
        self.s.escribir = self._llega
        self._pintar()

    def _pintar(self):
        raya = "─" * 40
        self.s.flujo.feed(f"\x1b[2J\x1b[Hhola\r\n{raya}\r\n❯\xa0{self.caja}\r\n{raya}\r\n  modo")

    def _llega(self, texto):
        if texto == "\x13":
            self.caja, self.apartado = ("", self.caja) if self.caja else (self.apartado, "")
        elif texto == "\r":
            self.enviado.append(self.caja)
        elif texto.startswith("\x7f"):
            self.caja = self.caja[:-len(texto)]
        else:
            self.caja += texto
        self._pintar()

    def test_aparta_lo_escrito(self):
        self.caja = "un borrador"
        self._pintar()
        list(self.s.abrir_conversaciones())
        self.assertEqual((self.enviado, self.apartado), (["/resume"], "un borrador"))

    def test_vacio(self):
        list(self.s.abrir_conversaciones())
        self.assertEqual(self.enviado, ["/resume"])

    def test_vacio_con_algo_apartado_de_antes(self):
        self.apartado = "de antes"
        list(self.s.abrir_conversaciones())
        self.assertEqual((self.enviado, self.apartado), (["/resume"], "de antes"))

    def test_si_pregunta_algo_no_toca_nada(self):
        self.s.escribir = self.enviado.append
        self.s.flujo.feed("\x1b[2J\x1b[H" + "─" * 40 + "\r\n ¿Permitir?\r\n ❯ 1. Sí\r\n   2. No")
        list(self.s.abrir_conversaciones())
        self.assertEqual(self.enviado, [])


if __name__ == "__main__":
    unittest.main()
