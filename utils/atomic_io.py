"""
# atomic_io.py
Escritura atómica: se escribe en un temporal de la misma carpeta y se reemplaza el
destino solo si todo salió bien. Si algo falla, el archivo anterior queda intacto.
"""
import json
import os
import tempfile
from contextlib import contextmanager


@contextmanager
def atomic_target(path: str):
    """Entrega una ruta temporal; al salir sin error reemplaza `path` de forma atómica."""
    dst = os.path.abspath(path)
    folder = os.path.dirname(dst)
    os.makedirs(folder, exist_ok=True)
    ext = os.path.splitext(dst)[1]
    fd, tmp = tempfile.mkstemp(prefix=".~tmp_", suffix=ext, dir=folder)
    os.close(fd)
    try:
        yield tmp
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def atomic_write_json(path: str, data) -> None:
    with atomic_target(path) as tmp:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
