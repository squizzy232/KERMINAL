<p align="center">
  <img src="Logo.png" alt="Logo de KERMINAL" width="160">
</p>

# KERMINAL

Una terminal con tu lista de comandos al lado. Guárdalos una vez y ejecútalos con un clic.

![KERMINAL](KERMINAL.png)

![Edición](EDICION.png)

## Requisitos

- Linux con escritorio gráfico (X11 o XWayland)
- Python 3 con Tkinter (en Debian/Ubuntu: `sudo apt install python3-tk`)

## Cómo usarlo

```sh
git clone https://github.com/squizzy232/KERMINAL.git
cd KERMINAL
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 kerminal.py
```

La primera vez te preguntará si quieres añadirlo al menú de aplicaciones.

Tus comandos se guardan en `comandos.db` y tus ajustes en `ajustes.json`, los dos junto al programa.

## Funciones

- **Terminal integrada:** usa tu shell de siempre (Bash, Fish, Zsh...).
- **Lista de comandos:** guarda desde una línea hasta scripts de varios pasos y ejecútalos con **▶**.
- **Editar y ordenar:** desde el menú **⋯** puedes editar, reordenar o borrar tus comandos.
- **Parar:** el botón **■** manda Ctrl+C al comando en marcha.
- **Terminal externa:** si la integrada está ocupada, ejecuta el comando en otra ventana.
- **Modo superusuario:** abre una sesión con `sudo -s`. Para volver, pulsa **Salir de superusuario** o escribe `exit`.

## Compilar (opcional)

```sh
.venv/bin/pip install -r requirements-build.txt
PATH="$PWD/.venv/bin:$PATH" ./empaquetar.sh
```

Genera el ejecutable y los paquetes en `dist/`.
