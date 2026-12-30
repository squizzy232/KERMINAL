#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
destino="$PWD/dist"
mkdir -p "$destino"
trabajo=$(mktemp -d)
trap 'rm -rf -- "$trabajo"' EXIT
export PYINSTALLER_CONFIG_DIR="$trabajo/cache"
mkdir -p "$trabajo/fuentes/KERMINAL"
cp -r kerminal.py modulos uso.py ia.py kerminal.desktop Logo.png titulos.png llamas.png llamas_abajo.png generar_titulos.py generar_llamas.py fuentes pruebas LICENSE README.md .gitignore requirements.txt requirements-ia.txt requirements-build.txt empaquetar.sh "$trabajo/fuentes/KERMINAL/"
cd "$trabajo"
tar --owner=0 --group=0 --numeric-owner -czf "$destino/KERMINAL-fuentes.tar.gz" -C fuentes KERMINAL
python3 -m PyInstaller --onefile --name kerminal --noupx --log-level WARN \
    --add-data "$trabajo/fuentes/KERMINAL/Logo.png:." \
    --add-data "$trabajo/fuentes/KERMINAL/titulos.png:." \
    --add-data "$trabajo/fuentes/KERMINAL/llamas.png:." \
    --add-data "$trabajo/fuentes/KERMINAL/llamas_abajo.png:." \
    --add-data "$trabajo/fuentes/KERMINAL/kerminal.desktop:." \
    --add-data "$trabajo/fuentes/KERMINAL/ia.py:." fuentes/KERMINAL/kerminal.py
mkdir -p KERMINAL/licencias
cp dist/kerminal fuentes/KERMINAL/kerminal.desktop fuentes/KERMINAL/README.md fuentes/KERMINAL/requirements-ia.txt KERMINAL/
cp fuentes/KERMINAL/Logo.png KERMINAL/kerminal.png
cat > KERMINAL/instalar-acceso.sh <<'SH'
#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! command -v desktop-file-install >/dev/null; then
    echo "Para añadir el acceso al menú, instala desktop-file-utils." >&2
    exit 1
fi
destino="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$destino"
programa=$(printf '%s' "$PWD/kerminal" | sed 's/%/%%/g')
desktop-file-install --dir="$destino" --set-icon="$PWD/kerminal.png" \
    --set-exec="\"$programa\"" kerminal.desktop
SH
chmod +x KERMINAL/instalar-acceso.sh
python3 - <<'PY'
from importlib.metadata import distribution
from pathlib import Path
import sysconfig
import zipapp
import shutil

salida = Path("KERMINAL/licencias")
shutil.copyfile("fuentes/KERMINAL/LICENSE", salida / "KERMINAL.txt")
for paquete in ("pyte", "wcwidth", "pyinstaller"):
    dist = distribution(paquete)
    for archivo in dist.files:
        if archivo.name.lower() in ("license", "copying.txt", "authors", "license.txt"):
            shutil.copyfile(dist.locate_file(archivo), salida / f"{paquete}-{archivo.name}")
portable = Path("portable")
portable.mkdir()
shutil.copyfile("fuentes/KERMINAL/kerminal.py", portable / "__main__.py")
shutil.copyfile("fuentes/KERMINAL/uso.py", portable / "uso.py")
shutil.copytree("fuentes/KERMINAL/modulos", portable / "modulos", ignore=shutil.ignore_patterns("__pycache__"))
for nombre in ("Logo.png", "titulos.png", "llamas.png", "llamas_abajo.png", "kerminal.desktop", "ia.py"):
    shutil.copyfile(Path("fuentes/KERMINAL") / nombre, portable / nombre)
shutil.copyfile("fuentes/KERMINAL/LICENSE", portable / "LICENSE")
for paquete in ("pyte", "wcwidth"):
    dist = distribution(paquete)
    for archivo in dist.files:
        if archivo.parts[0] == paquete and archivo.suffix == ".py":
            destino = portable / archivo
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dist.locate_file(archivo), destino)
    for aviso in salida.glob(f"{paquete}-*"):
        shutil.copyfile(aviso, portable / aviso.name)
zipapp.create_archive(portable, "KERMINAL.pyz", interpreter="/usr/bin/env python3", compressed=True)

for nombre, archivo in [
    ("Python", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"),
    ("Tcl", Path("/usr/share/licenses/tcl/license.terms")),
    ("Tk", Path("/usr/share/licenses/tk/license.terms")),
]:
    if archivo.is_file():
        shutil.copyfile(archivo, salida / f"{nombre}.txt")
PY
paquete="KERMINAL-Linux-$(uname -m).tar.gz"
tar --owner=0 --group=0 --numeric-owner -czf "$destino/$paquete" KERMINAL
install -m 755 KERMINAL/kerminal "$destino/kerminal"
install -m 755 KERMINAL.pyz "$destino/KERMINAL.pyz"
cd "$destino"
sha256sum "$paquete" KERMINAL-fuentes.tar.gz KERMINAL.pyz kerminal > SHA256SUMS
sha256sum -c SHA256SUMS
