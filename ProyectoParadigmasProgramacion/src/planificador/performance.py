from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TypeVar

from .parallel import (
    EvaluadorGenetico,
    EvaluadorPlanificacion,
    EvaluadorReglas,
    ParametroInvalido,
    ResultadoEjecucion,
    crear_escenario_prueba,
    ejecutar_paralelo,
    ejecutar_secuencial,
    generar_semillas,
)

A = TypeVar("A")
R = TypeVar("R")

UMBRAL = 0.05


def aceleracion(t_secuencial: float, t_paralelo: float) -> float:
    if t_paralelo <= 0:
        raise ParametroInvalido("t_paralelo debe ser > 0")
    return t_secuencial / t_paralelo


def eficiencia(acel: float, procesos: int) -> float:
    if procesos < 1:
        raise ParametroInvalido("procesos debe ser >= 1")
    return acel / procesos


def fraccion_serial_implicita(acel: float, procesos: int) -> float | None:
    if procesos <= 1 or acel <= 0:
        return None
    return (1 / acel - 1 / procesos) / (1 - 1 / procesos)


def interpretar(acel: float, procesos: int) -> str:
    if acel >= 1 + UMBRAL:
        return (f"Aceleración de {acel:.2f}x con {procesos} procesos "
                f"(eficiencia {eficiencia(acel, procesos):.0%}).")
    if acel <= 1 - UMBRAL:
        return (f"Desaceleración ({acel:.2f}x): la sobrecarga de crear procesos y "
                f"serializar datos supera el beneficio para esta carga.")
    return f"Sin diferencia significativa ({acel:.2f}x) entre ambas modalidades."


def estadisticas(muestras: Sequence[float]) -> dict[str, float]:
    return {
        "mediana": statistics.median(muestras),
        "media": statistics.fmean(muestras),
        "desv_est": statistics.stdev(muestras) if len(muestras) > 1 else 0.0,
        "min": min(muestras),
        "max": max(muestras),
    }


@dataclass(frozen=True)
class InformeComparacion:
    evaluaciones: int
    procesos: int
    repeticiones: int
    t_secuencial_s: float
    t_paralelo_s: float
    aceleracion: float
    eficiencia: float
    fraccion_serial: float | None
    equivalentes: bool
    fallos_secuencial: int
    fallos_paralelo: int
    observacion: str
    muestras_secuencial: tuple[float, ...]
    muestras_paralelo: tuple[float, ...]


def comparar(funcion: Callable[[A], R], tareas: Sequence[A], procesos: int,
             repeticiones: int = 3) -> InformeComparacion:
    if repeticiones < 1:
        raise ParametroInvalido("repeticiones debe ser >= 1")
    seq: list[ResultadoEjecucion] = []
    par: list[ResultadoEjecucion] = []
    for _ in range(repeticiones):
        seq.append(ejecutar_secuencial(funcion, tareas))
        par.append(ejecutar_paralelo(funcion, tareas, procesos))

    ref = seq[0].valores
    equivalentes = all(e.valores == ref for e in (*seq, *par))
    t_s = statistics.median(e.duracion_s for e in seq)
    t_p = statistics.median(e.duracion_s for e in par)
    acel = aceleracion(t_s, t_p)
    return InformeComparacion(
        evaluaciones=len(tareas), procesos=procesos, repeticiones=repeticiones,
        t_secuencial_s=t_s, t_paralelo_s=t_p, aceleracion=acel,
        eficiencia=eficiencia(acel, procesos),
        fraccion_serial=fraccion_serial_implicita(acel, procesos),
        equivalentes=equivalentes,
        fallos_secuencial=len(seq[-1].fallos), fallos_paralelo=len(par[-1].fallos),
        observacion=interpretar(acel, procesos),
        muestras_secuencial=tuple(e.duracion_s for e in seq),
        muestras_paralelo=tuple(e.duracion_s for e in par),
    )


def formatear(inf: InformeComparacion) -> str:
    equiv = "SÍ" if inf.equivalentes else "NO (revisar: resultados distintos)"
    return "\n".join([
        f"Evaluaciones: {inf.evaluaciones} | Procesos: {inf.procesos} | Repeticiones: {inf.repeticiones}",
        f"Tiempo secuencial (mediana): {inf.t_secuencial_s:.3f} s",
        f"Tiempo paralelo   (mediana): {inf.t_paralelo_s:.3f} s",
        f"Aceleración: {inf.aceleracion:.2f}x | Eficiencia: {inf.eficiencia:.0%}",
        f"Resultados equivalentes: {equiv}",
        f"Fallos (seq/par): {inf.fallos_secuencial}/{inf.fallos_paralelo}",
        f"Observación: {inf.observacion}",
    ])


def entorno() -> dict[str, object]:
    return {
        "python": sys.version.split()[0],
        "plataforma": platform.platform(),
        "procesador": platform.processor() or platform.machine(),
        "nucleos_logicos": os.cpu_count(),
        "metodo_inicio_mp": __import__("multiprocessing").get_start_method(),
        "reloj": "time.perf_counter (monotónico)",
    }


CARGAS = ("sintetica", "reglas", "genetico")


def crear_evaluador(carga: str, escenario, poblacion: int, generaciones: int):
    if carga == "sintetica":
        return EvaluadorPlanificacion(escenario)
    if carga == "reglas":
        return EvaluadorReglas(escenario)
    if carga == "genetico":
        return EvaluadorGenetico(escenario, poblacion, generaciones)
    raise ParametroInvalido(f"carga desconocida: {carga!r} (use {', '.join(CARGAS)})")


def ejecutar_experimento(evaluaciones: int, procesos: Sequence[int], actividades: int,
                         recursos: int, repeticiones: int, semilla: int,
                         salida: Path, carga: str = "sintetica", poblacion: int = 8,
                         generaciones: int = 5) -> list[InformeComparacion]:
    salida.mkdir(parents=True, exist_ok=True)
    escenario = crear_escenario_prueba(actividades, recursos, semilla)
    evaluador = crear_evaluador(carga, escenario, poblacion, generaciones)
    tareas = generar_semillas(evaluaciones, semilla)
    informes: list[InformeComparacion] = []
    for p in procesos:
        print(f"[inicio] {evaluaciones} evaluaciones, {p} proceso(s)...", flush=True)
        inf = comparar(evaluador, tareas, p, repeticiones)
        print(formatear(inf), "\n", flush=True)
        informes.append(inf)

    config = {
        "fecha_epoch": time.time(),
        "semilla": semilla, "escenario": escenario.resumen(), "carga": carga,
        "poblacion_genetico": poblacion, "generaciones_genetico": generaciones,
        "evaluaciones": evaluaciones, "procesos": list(procesos),
        "actividades_por_evaluacion": actividades, "recursos_por_evaluacion": recursos,
        "repeticiones": repeticiones, "entorno": entorno(),
    }
    (salida / "rf07_config.json").write_text(
        json.dumps({"configuracion": config, "informes": [asdict(i) for i in informes]},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    with (salida / "rf07_resultados.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["evaluaciones", "procesos", "repeticiones", "t_seq_s", "t_par_s",
                    "aceleracion", "eficiencia", "equivalentes"])
        for i in informes:
            w.writerow([i.evaluaciones, i.procesos, i.repeticiones,
                        f"{i.t_secuencial_s:.4f}", f"{i.t_paralelo_s:.4f}",
                        f"{i.aceleracion:.3f}", f"{i.eficiencia:.3f}", i.equivalentes])
    print(f"Resultados guardados en {salida.resolve()}")
    return informes


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RF-07: comparar secuencial vs. paralelo")
    ap.add_argument("--evaluaciones", type=int, default=500)
    ap.add_argument("--procesos", type=int, nargs="+", default=[1, 2, 4])
    ap.add_argument("--actividades", type=int, default=500)
    ap.add_argument("--recursos", type=int, default=50)
    ap.add_argument("--repeticiones", type=int, default=5)
    ap.add_argument("--semilla", type=int, default=2026)
    ap.add_argument("--salida", type=Path, default=Path("resultados"))
    ap.add_argument("--carga", choices=CARGAS, default="sintetica")
    ap.add_argument("--poblacion", type=int, default=8)
    ap.add_argument("--generaciones", type=int, default=5)
    a = ap.parse_args(argv)
    try:
        ejecutar_experimento(a.evaluaciones, a.procesos, a.actividades, a.recursos,
                             a.repeticiones, a.semilla, a.salida, a.carga,
                             a.poblacion, a.generaciones)
    except ParametroInvalido as exc:
        print(f"[error de validación] {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
