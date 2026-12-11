"""Ejecutar desde la raíz del proyecto: python main.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from planificador.main import main  # noqa: E402

if __name__ == "__main__":
    # La guarda es necesaria en Windows para el procesamiento paralelo.
    raise SystemExit(main())
