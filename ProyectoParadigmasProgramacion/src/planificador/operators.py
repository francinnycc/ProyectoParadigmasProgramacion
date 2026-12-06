"""Operadores para cromosomas con un gen por actividad pendiente."""

from dataclasses import dataclass
from random import Random
from typing import TypeVar

from .fitness import Fitness


@dataclass(frozen=True, slots=True)
class Gen:
    actividad_id: str
    preferir_costo: bool = False


Cromosoma = tuple[Gen, ...]
T = TypeVar("T")


def seleccionar(poblacion: list[tuple[Fitness, T]], azar: Random) -> T:
    """Elegir el mejor de hasta tres individuos de la población."""
    torneo = azar.sample(poblacion, min(3, len(poblacion)))
    return min(torneo, key=lambda individuo: individuo[0])[1]


def cruzar(primero: Cromosoma, segundo: Cromosoma, azar: Random) -> Cromosoma:
    """Conservar un segmento y completar con el orden del segundo padre."""
    if not primero:
        return primero
    inicio, fin = sorted(azar.sample(range(len(primero) + 1), 2))
    segmento = primero[inicio:fin]
    usados = {gen.actividad_id for gen in segmento}
    restantes = tuple(gen for gen in segundo if gen.actividad_id not in usados)
    return restantes[:inicio] + segmento + restantes[inicio:]


def mutar(cromosoma: Cromosoma, azar: Random) -> Cromosoma:
    if not cromosoma:
        return cromosoma
    genes = list(cromosoma)
    if len(genes) > 1 and azar.random() < 0.5:
        primero, segundo = azar.sample(range(len(genes)), 2)
        genes[primero], genes[segundo] = genes[segundo], genes[primero]
    else:
        indice = azar.randrange(len(genes))
        gen = genes[indice]
        genes[indice] = Gen(gen.actividad_id, not gen.preferir_costo)
    return tuple(genes)
