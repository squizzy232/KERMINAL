"""Lo que se guarda: la lista de comandos y los ajustes."""
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from .comun import AJUSTES


class Base:

    def __init__(self, archivo):
        if isinstance(archivo, Path):
            archivo.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not archivo.exists():
                archivo.touch(mode=0o600, exist_ok=True)
        self.con = sqlite3.connect(archivo)
        self.con.row_factory = sqlite3.Row
        with self.con:
            self.con.execute("""
                CREATE TABLE IF NOT EXISTS comandos (
                    id       INTEGER PRIMARY KEY,
                    nombre   TEXT NOT NULL,
                    comando  TEXT NOT NULL,
                    posicion INTEGER NOT NULL,
                    creado   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    cambiado TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )""")

    def lista(self):
        filas = self.con.execute("SELECT id, nombre, comando FROM comandos "
                                 "ORDER BY posicion, id")
        return [dict(f) for f in filas]

    def nuevo(self, nombre, comando):
        with self.con:
            cursor = self.con.execute(
                "INSERT INTO comandos (nombre, comando, posicion) VALUES "
                "(?, ?, (SELECT COALESCE(MAX(posicion), -1) + 1 FROM comandos))",
                (nombre, comando))
        return {"id": cursor.lastrowid, "nombre": nombre, "comando": comando}

    def cambiar(self, c):
        with self.con:
            self.con.execute("UPDATE comandos SET nombre = ?, comando = ?, "
                             "cambiado = datetime('now', 'localtime') WHERE id = ?",
                             (c["nombre"], c["comando"], c["id"]))

    def borrar(self, c):
        with self.con:
            self.con.execute("DELETE FROM comandos WHERE id = ?", (c["id"],))

    def ordenar(self, comandos):
        with self.con:
            self.con.executemany("UPDATE comandos SET posicion = ? WHERE id = ?",
                                 [(i, c["id"]) for i, c in enumerate(comandos)])

    def cerrar(self):
        self.con.close()


def cargar_ajustes():
    try:
        with open(AJUSTES, encoding="utf-8") as f:
            ajustes = json.load(f)
        return ajustes if isinstance(ajustes, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar_texto(destino, texto):
    destino.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, nombre = tempfile.mkstemp(dir=destino.parent, prefix=destino.stem + "-", suffix=".tmp")
    temporal = Path(nombre)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)


def guardar_ajustes(ajustes):
    _guardar_texto(AJUSTES, json.dumps(ajustes, ensure_ascii=False, indent=2))
