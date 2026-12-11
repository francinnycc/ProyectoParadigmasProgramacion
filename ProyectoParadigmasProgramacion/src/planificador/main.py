"""Punto de entrada del sistema (Persona 6).

    python main.py                       # desde la raíz del proyecto
    python main.py --db otra_base.db
    python -m planificador.main          # con src/ en PYTHONPATH
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from .interface import AplicacionConsola
from .persistence import RUTA_PREDETERMINADA, ErrorPersistencia, RepositorioSQLite


def main(argv: Sequence[str] | None = None) -> int:
    if sys.version_info < (3, 12):
        print("Se requiere Python 3.12 o superior.", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description="Sistema de planificación de recursos")
    parser.add_argument("--db", type=Path, default=RUTA_PREDETERMINADA,
                        help=f"base de datos SQLite (predeterminada: {RUTA_PREDETERMINADA})")
    argumentos = parser.parse_args(argv)
    try:
        repositorio = RepositorioSQLite(argumentos.db)
    except ErrorPersistencia as error:
        print(f"[error] {error}", file=sys.stderr)
        return 2
    with repositorio:
        try:
            AplicacionConsola(repositorio, carpeta_datos=argumentos.db.parent).ejecutar()
        except (KeyboardInterrupt, EOFError):
            print("\nSesión finalizada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
