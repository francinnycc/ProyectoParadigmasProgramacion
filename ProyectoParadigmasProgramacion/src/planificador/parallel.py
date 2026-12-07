from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from random import Random
from typing import Any, Generic, TypeVar

from .fitness import Fitness, calcular_fitness
from .functional import costo_total_asignaciones, retraso_total
from .genetic_algorithm import ConfiguracionGenetica, planificar_genetico
from .metrics import calcular_metricas
from .models import (
    Actividad,
    Asignacion,
    Escenario,
    Intervalo,
    Prioridad,
    RecursoEquipo,
    RecursoHumano,
    UnidadOperativa,
)

A = TypeVar("A")
R = TypeVar("R")

HABILIDADES = ("electrica", "mecanica", "redes", "calidad", "soldadura")
BASE = datetime(2026, 3, 2, 8, 0)


class ErrorParalelo(Exception):
    pass


class ParametroInvalido(ValueError):
    pass


def crear_escenario_prueba(
    n_actividades: int, n_recursos: int, semilla: int
) -> Escenario:

    if n_actividades < 1 or n_recursos < 1:
        raise ParametroInvalido("n_actividades y n_recursos deben ser >= 1")
    rng = Random(semilla)
    escenario = Escenario(f"PRUEBA-{semilla}", "Escenario sintético", semilla)
    clases = (RecursoHumano, RecursoEquipo, UnidadOperativa)
    for i in range(n_recursos):
        escenario.agregar_recurso(
            clases[i % 3](
                id=f"R{i + 1:03d}",
                nombre=f"Recurso {i + 1}",
                capacidad=rng.randint(1, 3),
                disponibilidad=[Intervalo(BASE, BASE + timedelta(days=60))],
                costo_por_hora=float(rng.randrange(1000, 9000)),
                habilidades=rng.sample(HABILIDADES, rng.randint(1, 3)),
            )
        )
    for i in range(n_actividades):
        inicio = BASE + timedelta(hours=rng.randrange(0, 24 * 7))
        duracion = rng.randint(1, 8)
        previas = [f"A{j + 1:03d}" for j in range(i)]
        escenario.agregar_actividad(
            Actividad(
                id=f"A{i + 1:03d}",
                descripcion=f"Actividad {i + 1}",
                duracion=duracion,
                prioridad=rng.choice(list(Prioridad)),
                inicio_permitido=inicio,
                fecha_limite=inicio + timedelta(hours=duracion + rng.randint(2, 72)),
                cantidad_recursos=rng.randint(1, min(2, n_recursos)),
                habilidades_requeridas=rng.sample(HABILIDADES, 1),
                dependencias=rng.sample(previas, min(len(previas), rng.randint(0, 2))),
            )
        )
    return escenario


@dataclass(frozen=True)
class ResultadoEvaluacion:
    semilla: int
    costo: float
    conflictos: int
    retraso_h: float


def plan_aleatorio(escenario: Escenario, semilla: int) -> tuple[Asignacion, ...]:
    """Planificación pseudoaleatoria reproducible."""
    rng = Random(semilla)
    recursos = escenario.recursos
    asignaciones: list[Asignacion] = []
    for act in escenario.actividades:
        elegidos = rng.sample(recursos, min(act.cantidad_recursos, len(recursos)))
        inicio = act.inicio_permitido + timedelta(minutes=rng.randrange(0, 14400))
        costo = sum(r.costo_de(act.horas) for r in elegidos)
        asignaciones.append(
            Asignacion(act.id, tuple(r.id for r in elegidos), inicio, inicio + act.duracion, costo)
        )
    return tuple(asignaciones)


@dataclass(frozen=True)
class EvaluadorPlanificacion:
    """Carga sintética ligera: cuenta traslapes por recurso sin usar el motor de reglas."""

    escenario: Escenario

    def __call__(self, semilla: int) -> ResultadoEvaluacion:
        asignaciones = plan_aleatorio(self.escenario, semilla)
        conflictos = 0
        for i, a in enumerate(asignaciones):
            ra = set(a.recursos_ids)
            for b in asignaciones[i + 1 :]:
                if ra.intersection(b.recursos_ids) and a.inicio < b.fin and b.inicio < a.fin:
                    conflictos += 1
        return ResultadoEvaluacion(
            semilla,
            costo_total_asignaciones(asignaciones),
            conflictos,
            retraso_total(asignaciones, self.escenario.actividades),
        )


@dataclass(frozen=True)
class ResultadoReglas:
    semilla: int
    factible: bool
    incidencias: int
    costo: float
    retraso_h: float
    fitness: Fitness | None


@dataclass(frozen=True)
class EvaluadorReglas:
    """Valida con el motor de reglas y calcula el fitness."""

    escenario: Escenario

    def __call__(self, semilla: int) -> ResultadoReglas:
        m = calcular_metricas(self.escenario, plan_aleatorio(self.escenario, semilla))
        return ResultadoReglas(
            semilla, m.factible, m.total_incidencias, m.costo_total,
            m.retraso_total_horas, calcular_fitness(m),
        )


@dataclass(frozen=True)
class ResumenGenetico:
    semilla: int
    factible: bool
    asignadas: int
    costo: float
    retraso_h: float
    fitness: Fitness


@dataclass(frozen=True)
class EvaluadorGenetico:
    """Una ejecución completa del algoritmo genético por semilla."""

    escenario: Escenario
    poblacion: int = 8
    generaciones: int = 5

    def __call__(self, semilla: int) -> ResumenGenetico:
        config = ConfiguracionGenetica(self.poblacion, self.generaciones, semilla=semilla)
        res = planificar_genetico(self.escenario, config)
        m = res.plan.metricas
        return ResumenGenetico(
            semilla, m.factible, m.actividades_asignadas, m.costo_total,
            m.retraso_total_horas, res.historial[-1],
        )


def generar_semillas(n: int, semilla_base: int) -> tuple[int, ...]:
    if n < 1:
        raise ParametroInvalido("El número de evaluaciones debe ser >= 1")
    maestro = Random(semilla_base)
    return tuple(maestro.randrange(2**31) for _ in range(n))


@dataclass(frozen=True)
class ResultadoTarea(Generic[R]):
    indice: int
    ok: bool
    valor: R | None = None
    error: str | None = None


@dataclass(frozen=True)
class ResultadoEjecucion(Generic[R]):
    modalidad: str
    procesos: int
    duracion_s: float
    resultados: tuple[ResultadoTarea[R], ...]

    @property
    def valores(self) -> tuple[R | None, ...]:
        return tuple(r.valor for r in self.resultados)

    @property
    def fallos(self) -> tuple[ResultadoTarea[R], ...]:
        return tuple(r for r in self.resultados if not r.ok)


def _seguro(funcion: Callable[[A], R], tarea: A) -> tuple[bool, Any, str | None]:
    try:
        return True, funcion(tarea), None
    except Exception as exc:  # noqa: BLE001
        return False, None, f"{type(exc).__name__}: {exc}"


def _empaquetar(
    salidas: Sequence[tuple[bool, Any, str | None]],
) -> tuple[ResultadoTarea, ...]:
    return tuple(ResultadoTarea(i, ok, v, e) for i, (ok, v, e) in enumerate(salidas))


def ejecutar_secuencial(
    funcion: Callable[[A], R], tareas: Sequence[A]
) -> ResultadoEjecucion[R]:
    t0 = time.perf_counter()
    salidas = [_seguro(funcion, t) for t in tareas]
    duracion = time.perf_counter() - t0
    return ResultadoEjecucion("secuencial", 1, duracion, _empaquetar(salidas))


def ejecutar_paralelo(
    funcion: Callable[[A], R],
    tareas: Sequence[A],
    procesos: int,
    chunksize: int | None = None,
) -> ResultadoEjecucion[R]:
    if procesos < 1:
        raise ParametroInvalido("El número de procesos debe ser >= 1")
    if chunksize is None:
        chunksize = max(1, len(tareas) // (procesos * 4))
    if chunksize < 1:
        raise ParametroInvalido("chunksize debe ser >= 1")
    t0 = time.perf_counter()
    try:
        with ProcessPoolExecutor(max_workers=procesos) as pool:
            salidas = list(
                pool.map(partial(_seguro, funcion), tareas, chunksize=chunksize)
            )
    except BrokenProcessPool as exc:
        raise ErrorParalelo(f"Un proceso trabajador terminó abruptamente: {exc}") from exc
    duracion = time.perf_counter() - t0
    return ResultadoEjecucion("paralelo", procesos, duracion, _empaquetar(salidas))
