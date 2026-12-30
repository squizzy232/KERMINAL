<p align="center">
  <img src="Logo.png" alt="Logo de KERMINAL" width="160">
</p>

# KERMINAL

Una terminal con tu lista de comandos al lado y una ventana emergente con la IA que mas te guste para consultar dudas.

![KERMINAL](KERMINAL.gif)

![Edición](EDICION.png)

![Panel de IA](IA.gif)

## Requisitos

- Linux con escritorio gráfico (X11 o XWayland)
- Python 3 con Tkinter (en Debian/Ubuntu: `sudo apt install python3-tk`)

## Cómo usarlo

**Lo más rápido:** descarga [KERMINAL.pyz](https://github.com/squizzy232/KERMINAL/releases/latest/download/KERMINAL.pyz), ponlo en una carpeta propia (ahí guarda tus datos) y ábrelo:

```sh
python3 KERMINAL.pyz
```

En distribuciones muy recientes (glibc 2.44 o posterior) también vale el [ejecutable](https://github.com/squizzy232/KERMINAL/releases/latest/download/KERMINAL-Linux-x86_64.tar.gz), que no necesita Python.

**Desde el código:**

```sh
git clone https://github.com/squizzy232/KERMINAL.git
cd KERMINAL
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 kerminal.py
```

Para el panel de IA (opcional, unos 550 MB):

```sh
.venv/bin/pip install -r requirements-ia.txt
```

La primera vez te preguntará si quieres añadirlo al menú de aplicaciones.

Tus comandos se guardan en `comandos.db` y tus ajustes en `ajustes.json`, los dos junto al programa. Las sesiones de las IA, en `perfil-ia/`: no compartas esa carpeta.

## Funciones

- **Terminal integrada:** usa tu shell de siempre (Bash, Fish, Zsh...).
- **Lista de comandos:** guarda desde una línea hasta scripts de varios pasos y ejecútalos con **▶**.
- **Resultado:** al acabar, **✓** o **✗** con el código de salida, también si falla un paso a mitad de un script.
- **Editar y ordenar:** desde el menú **⋯** puedes editar, reordenar o borrar tus comandos.
- **Parar:** el botón **■** manda Ctrl+C al comando en marcha.
- **IA:** el botón **IA** abre ChatGPT, Claude o Gemini, con tu cuenta, en una ventana pegada a la derecha.
- **Modo superusuario:** abre una sesión con `sudo -s`. Para volver, pulsa **Salir de superusuario** o escribe `exit`.

## Con Claude Code

Si abres [Claude Code](https://code.claude.com) en la terminal, KERMINAL lo detecta y añade:

![Claude Code en KERMINAL](CLAUDE.gif)

- **Barras de uso:** arriba, cuánto llevas gastado de la sesión y de la semana, y cuánto falta para que se renueven.
- **Botón 💬:** abajo a la izquierda, abre tus conversaciones anteriores (`/resume`) sin perder lo que tengas a medio escribir.

Al cerrar Claude Code, desaparecen.

## Compilar (opcional)

```sh
.venv/bin/pip install -r requirements-build.txt
PATH="$PWD/.venv/bin:$PATH" ./empaquetar.sh
```

Genera el ejecutable y los paquetes en `dist/`.
