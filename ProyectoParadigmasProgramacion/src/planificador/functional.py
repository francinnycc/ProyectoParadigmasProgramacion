from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from functools import reduce
from typing import TypeVar

from .models import Actividad, Asignacion, Escenario, Recurso

T = TypeVar("T")
K = TypeVar("K")


def componer(*funciones: Callable) -> Callable:
    return reduce(lambda f, g: lambda x: f(g(x)), funciones)


def agrupar_por(
    clave: Callable[[T], K], elementos: Iterable[T]
) -> dict[K, tuple[T, ...]]:

    def paso(acc: Mapping[K, tuple[T, ...]], x: T) -> dict[K, tuple[T, ...]]:
        k = clave(x)
        return {**acc, k: (*acc.get(k, ()), x)}

    return reduce(paso, elementos, {})


def ordenar_por(
    clave: Callable[[T], object], elementos: Iterable[T], descendente: bool = False
) -> tuple[T, ...]:
    return tuple(sorted(elementos, key=clave, reverse=descendente))


def filtrar_activos_funcional(recursos: Iterable[Recurso]) -> tuple[Recurso, ...]:
    return tuple(filter(lambda r: r.esta_activo(), recursos))


def filtrar_activos_imperativo(recursos: Iterable[Recurso]) -> tuple[Recurso, ...]:
    resultado: list[Recurso] = []
    for r in recursos:
        if r.esta_activo():
            resultado.append(r)
    return tuple(resultado)


def costo_total_funcional(costos: Iterable[float]) -> float:
    return reduce(lambda a, b: a + b, costos, 0)


def costo_total_imperativo(costos: Iterable[float]) -> float:
    total = 0
    for c in costos:
        total += c
    return total


def costo_total_asignaciones(asignaciones: Iterable[Asignacion]) -> float:
    return costo_total_funcional(map(lambda a: a.costo, asignaciones))


def agrupar_por_prioridad_funcional(
    actividades: Iterable[Actividad],
) -> dict[int, tuple[Actividad, ...]]:
    return agrupar_por(lambda a: a.prioridad, actividades)


def agrupar_por_prioridad_imperativo(
    actividades: Iterable[Actividad],
) -> dict[int, tuple[Actividad, ...]]:
    grupos: dict[int, list[Actividad]] = {}
    for a in actividades:
        grupos.setdefault(a.prioridad, []).append(a)
    return {k: tuple(v) for k, v in grupos.items()}


def contar_activos(recursos: Iterable[Recurso]) -> int:
    return sum(1 for _ in filter(lambda r: r.esta_activo(), recursos))


def conteo_por_prioridad(actividades: Iterable[Actividad]) -> dict[int, int]:
    return {k: len(v) for k, v in agrupar_por_prioridad_funcional(actividades).items()}


def horas_asignacion(a: Asignacion) -> float:
    return a.intervalo.duracion.total_seconds() / 3600


def costo_por_recurso(
    asignaciones: Iterable[Asignacion], recursos: Mapping[str, Recurso]
) -> dict[str, float]:
    pares = (
        (rid, recursos[rid].costo_de(horas_asignacion(a)))
        for a in asignaciones
        for rid in a.recursos_ids
    )
    return reduce(lambda acc, p: {**acc, p[0]: acc.get(p[0], 0.0) + p[1]}, pares, {})


def retraso_horas(a: Asignacion, limite: datetime) -> float:
    return max(0.0, (a.fin - limite).total_seconds() / 3600)


def tareas_retrasadas(
    asignaciones: Iterable[Asignacion], actividades: Iterable[Actividad]
) -> tuple[tuple[str, float], ...]:
    limites = {act.id: act.fecha_limite for act in actividades}
    pares = map(
        lambda a: (a.actividad_id, retraso_horas(a, limites[a.actividad_id])),
        asignaciones,
    )
    return tuple(filter(lambda p: p[1] > 0, pares))


def retraso_total(
    asignaciones: Iterable[Asignacion], actividades: Iterable[Actividad]
) -> float:
    return sum(map(lambda p: p[1], tareas_retrasadas(asignaciones, actividades)))


def horas_disponibles(recursos: Iterable[Recurso]) -> dict[str, float]:
    return {
        r.id: sum(map(lambda i: i.duracion.total_seconds() / 3600, r.disponibilidad))
        for r in recursos
    }


def utilizacion_por_recurso(
    asignaciones: Iterable[Asignacion], recursos: Iterable[Recurso]
) -> dict[str, float]:
    disponibles = horas_disponibles(recursos)
    usadas = reduce(
        lambda acc, p: {**acc, p[0]: acc.get(p[0], 0.0) + p[1]},
        ((rid, horas_asignacion(a)) for a in asignaciones for rid in a.recursos_ids),
        {},
    )
    return {
        rid: (usadas.get(rid, 0.0) / h if h > 0 else 0.0)
        for rid, h in disponibles.items()
    }


def ordenar_actividades(actividades: Iterable[Actividad]) -> tuple[Actividad, ...]:
    return ordenar_por(lambda a: (-int(a.prioridad), a.fecha_limite, a.id), actividades)


def resumen_ejecucion(
    asignaciones: Iterable[Asignacion], escenario: Escenario
) -> dict[str, object]:
    asignaciones = tuple(asignaciones)
    recursos = {r.id: r for r in escenario.recursos}
    return {
        "recursos_activos": contar_activos(escenario.recursos),
        "actividades_por_prioridad": conteo_por_prioridad(escenario.actividades),
        "costo_total": costo_total_asignaciones(asignaciones),
        "costo_por_recurso": costo_por_recurso(asignaciones, recursos),
        "utilizacion": utilizacion_por_recurso(asignaciones, escenario.recursos),
        "tareas_retrasadas": tareas_retrasadas(asignaciones, escenario.actividades),
        "retraso_total_h": retraso_total(asignaciones, escenario.actividades),
    }
