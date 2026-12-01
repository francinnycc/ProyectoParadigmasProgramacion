from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .excepciones import (
    AutorreferenciaError,
    CicloDependenciasError,
    DependenciaInexistenteError,
)
from .models import Asignacion, Escenario, EstadoActividad, _validar_grafo
from .reports import CodigoRegla, Incidencia, Penalizacion


# Contexto para validar
@dataclass(frozen=True, slots=True)
class ContextoValidacion:
    escenario: Escenario
    asignaciones: tuple[Asignacion, ...]


Regla = Callable[[ContextoValidacion], Iterator[Incidencia]]


# Validar referencias
def referencias(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is None:
            yield Incidencia(
                CodigoRegla.REFERENCIA_INVALIDA,
                asignacion.actividad_id,
                'Actividad inexistente',
            )
        elif actividad.estado is EstadoActividad.CANCELADA:
            yield Incidencia(
                CodigoRegla.REFERENCIA_INVALIDA,
                asignacion.actividad_id,
                'Actividad cancelada',
            )
        for recurso_id in sorted(set(asignacion.recursos_ids)):
            if contexto.escenario.obtener_recurso(recurso_id) is None:
                yield Incidencia(
                    CodigoRegla.REFERENCIA_INVALIDA,
                    asignacion.actividad_id,
                    'Recurso inexistente',
                    recurso_id,
                )


# Validar recursos activos
def recursos_activos(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    for asignacion in contexto.asignaciones:
        for recurso_id in sorted(set(asignacion.recursos_ids)):
            recurso = contexto.escenario.obtener_recurso(recurso_id)
            if recurso is not None and not recurso.esta_activo():
                yield Incidencia(
                    CodigoRegla.RECURSO_INACTIVO,
                    asignacion.actividad_id,
                    'Recurso inactivo',
                    recurso_id,
                )


# Validar habilidades
def habilidades(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is None:
            continue
        for recurso_id in sorted(set(asignacion.recursos_ids)):
            recurso = contexto.escenario.obtener_recurso(recurso_id)
            if recurso is not None and not recurso.tiene_habilidades(actividad.habilidades_requeridas):
                yield Incidencia(
                    CodigoRegla.HABILIDAD_INCOMPATIBLE,
                    asignacion.actividad_id,
                    'Habilidades incompatibles',
                    recurso_id,
                    {
                        'faltantes': sorted(actividad.habilidades_requeridas - recurso.habilidades),
                    },
                )


# Validar disponibilidad
def disponibilidad(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    for asignacion in contexto.asignaciones:
        for recurso_id in sorted(set(asignacion.recursos_ids)):
            recurso = contexto.escenario.obtener_recurso(recurso_id)
            if recurso is None:
                continue
            # Verificar cobertura sin huecos
            tiempo_cubierto = asignacion.inicio
            try:
                for periodo in sorted(recurso.disponibilidad, key=lambda periodo: periodo.inicio):
                    if periodo.inicio > tiempo_cubierto:
                        break
                    tiempo_cubierto = max(tiempo_cubierto, periodo.fin)
                    if tiempo_cubierto >= asignacion.fin:
                        break
                cubierto = tiempo_cubierto >= asignacion.fin
            except TypeError:
                cubierto = False
            if not cubierto:
                yield Incidencia(
                    CodigoRegla.SIN_DISPONIBILIDAD,
                    asignacion.actividad_id,
                    'Disponibilidad insuficiente o fechas incompatibles',
                    recurso_id,
                    {
                        'inicio': asignacion.inicio.isoformat(),
                        'fin': asignacion.fin.isoformat(),
                    },
                )


# Validar capacidad simultánea
def capacidad(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    por_recurso = defaultdict(list)
    for asignacion in contexto.asignaciones:
        for recurso_id in sorted(set(asignacion.recursos_ids)):
            por_recurso[recurso_id].append(asignacion)
    for recurso_id, asignaciones in por_recurso.items():
        recurso = contexto.escenario.obtener_recurso(recurso_id)
        if recurso is None:
            continue
        eventos = defaultdict(list)
        for indice, asignacion in enumerate(asignaciones):
            eventos[asignacion.inicio].append((indice, True))
            eventos[asignacion.fin].append((indice, False))
        try:
            tiempos = sorted(eventos)
        except TypeError:
            yield Incidencia(
                CodigoRegla.CAPACIDAD_EXCEDIDA,
                asignaciones[0].actividad_id,
                'Fechas no comparables',
                recurso_id,
            )
            continue
        activos = set()
        for inicio, fin in zip(tiempos, tiempos[1:]):
            for indice, entra in eventos[inicio]:
                if entra:
                    activos.add(indice)
                else:
                    activos.discard(indice)
            if len(activos) > recurso.capacidad:
                actividades_ids = sorted(asignaciones[indice].actividad_id for indice in activos)
                yield Incidencia(
                    CodigoRegla.CAPACIDAD_EXCEDIDA,
                    actividades_ids[0],
                    'Capacidad concurrente excedida',
                    recurso_id,
                    {
                        'actividades': actividades_ids,
                        'capacidad': recurso.capacidad,
                        'concurrentes': len(activos),
                        'inicio': inicio.isoformat(),
                        'fin': fin.isoformat(),
                    },
                )


# Validar cantidad de recursos
def cantidad(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is None:
            continue
        recursos_distintos = set(asignacion.recursos_ids)
        cantidad_incorrecta = len(recursos_distintos) != actividad.cantidad_recursos
        recursos_duplicados = len(recursos_distintos) != len(asignacion.recursos_ids)

        if cantidad_incorrecta or recursos_duplicados:
            yield Incidencia(
                CodigoRegla.CANTIDAD_INCORRECTA,
                asignacion.actividad_id,
                'Cantidad incorrecta o recursos duplicados',
                contexto={
                    'requeridos': actividad.cantidad_recursos,
                    'distintos': len(recursos_distintos),
                    'ids': list(asignacion.recursos_ids),
                },
            )


# Validar dependencias
def dependencias(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    # Validar el grafo
    try:
        _validar_grafo({
            actividad.id: actividad
            for actividad in contexto.escenario.actividades
        })
    except CicloDependenciasError as error:
        yield Incidencia(
            CodigoRegla.DEPENDENCIA_INCUMPLIDA,
            error.cadena[0],
            str(error),
            contexto={'ciclo': list(error.cadena)},
        )
    except (AutorreferenciaError, DependenciaInexistenteError) as error:
        yield Incidencia(
            CodigoRegla.DEPENDENCIA_INCUMPLIDA,
            error.actividad_id,
            str(error),
        )
    por_actividad = defaultdict(list)
    for asignacion in contexto.asignaciones:
        por_actividad[asignacion.actividad_id].append(asignacion)
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is None:
            continue
        for dependencia_id in sorted(actividad.dependencias):
            dependencia = contexto.escenario.obtener_actividad(dependencia_id)
            asignaciones_previas = por_actividad[dependencia_id]
            try:
                cumplida = (
                    dependencia is not None
                    and dependencia.estado is not EstadoActividad.CANCELADA
                    and (
                    all(previa.fin <= asignacion.inicio for previa in asignaciones_previas)
                    if asignaciones_previas
                    else dependencia.estado is EstadoActividad.COMPLETADA
                    )
                )
            except TypeError:
                cumplida = False
            if not cumplida:
                yield Incidencia(
                    CodigoRegla.DEPENDENCIA_INCUMPLIDA,
                    asignacion.actividad_id,
                    'Dependencia no finalizada antes del inicio',
                    contexto={
                        'dependencia_id': dependencia_id,
                        'inicio': asignacion.inicio.isoformat(),
                        'finalizaciones': [periodo.fin.isoformat() for periodo in asignaciones_previas],
                    },
                )


# Validar inicio permitido
def inicio_permitido(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is None:
            continue
        try:
            valido = asignacion.inicio >= actividad.inicio_permitido
        except TypeError:
            valido = False
        if not valido:
            yield Incidencia(
                CodigoRegla.INICIO_NO_PERMITIDO,
                asignacion.actividad_id,
                'Inicio anterior al permitido o fechas incompatibles',
                contexto={
                    'inicio': asignacion.inicio.isoformat(),
                    'permitido': actividad.inicio_permitido.isoformat(),
                },
            )


# Validar conflictos
def conflictos(contexto: ContextoValidacion) -> Iterator[Incidencia]:
    # Validar duplicados y duración
    conteo = Counter(asignacion.actividad_id for asignacion in contexto.asignaciones)
    for actividad_id, total in conteo.items():
        if total > 1:
            yield Incidencia(
                CodigoRegla.CONFLICTO_ASIGNACION,
                actividad_id,
                'Actividad con múltiples asignaciones',
                contexto={'cantidad': total},
            )
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is not None and asignacion.fin - asignacion.inicio != actividad.duracion:
            yield Incidencia(
                CodigoRegla.CONFLICTO_ASIGNACION,
                asignacion.actividad_id,
                'Duración de asignación incorrecta',
                contexto={
                    'horas_requeridas': actividad.horas,
                    'horas_asignadas': (asignacion.fin - asignacion.inicio).total_seconds() / 3600,
                },
            )


# Calcular retrasos
def retrasos(contexto: ContextoValidacion) -> Iterator[Penalizacion]:
    for asignacion in contexto.asignaciones:
        actividad = contexto.escenario.obtener_actividad(asignacion.actividad_id)
        if actividad is not None:
            try:
                horas = (asignacion.fin - actividad.fecha_limite).total_seconds() / 3600
            except TypeError:
                continue
            if horas > 0:
                yield Penalizacion(asignacion.actividad_id, horas)


# Reglas del motor
REGLAS_PREDETERMINADAS: tuple[Regla, ...] = (
    referencias,
    recursos_activos,
    habilidades,
    disponibilidad,
    capacidad,
    cantidad,
    dependencias,
    inicio_permitido,
    conflictos,
)
